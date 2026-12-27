"""
Personal access tokens and the endpoints behind the mcp server.
Which of these a token may call is listed in services/api_tokens.py.
"""
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field

from app.api.deps import DbSession, RecruiterUser
from app.core.exceptions import BadRequestException, ForbiddenException
from app.models import McpActivity
from app.services import api_tokens
from app.services.mcp import McpService

router = APIRouter(prefix="/recruiter/mcp", tags=["MCP"])


class TokenCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    scope: Literal["read", "decide"] = "read"
    expires_in_days: int = Field(default=30, ge=1, le=365)


class ActivityCreate(BaseModel):
    tool: str = Field(min_length=1, max_length=60)


class PendingCreate(BaseModel):
    kind: Literal["note", "decision"]
    application_id: UUID | None = None
    content: str | None = Field(default=None, min_length=1, max_length=2000)
    group_id: UUID | None = None
    stage: str | None = None
    application_ids: list[UUID] = Field(default_factory=list, max_length=50)
    decision: Literal["advanced", "held", "rejected"] | None = None
    reason: str | None = Field(default=None, max_length=1000)


def _token_out(row) -> dict:
    return {
        "id": str(row.id),
        "name": row.name,
        "scope": row.scope,
        "expires_at": row.expires_at.isoformat() + "Z",
        "revoked_at": row.revoked_at and row.revoked_at.isoformat() + "Z",
        "last_used_at": row.last_used_at and row.last_used_at.isoformat() + "Z",
        "created_at": row.created_at.isoformat() + "Z",
    }


@router.get("/tokens")
async def list_tokens(session: DbSession, current_user: RecruiterUser):
    return [_token_out(t) for t in await api_tokens.list_tokens(session, current_user)]


@router.post("/tokens", status_code=201)
async def create_token(data: TokenCreate, session: DbSession, current_user: RecruiterUser):
    row, token = await api_tokens.create_token(
        session, current_user, data.name, data.scope, data.expires_in_days
    )
    # the only time the token is readable
    return {**_token_out(row), "token": token}


@router.delete("/tokens/{token_id}", status_code=204)
async def revoke_token(token_id: UUID, session: DbSession, current_user: RecruiterUser):
    await api_tokens.revoke_token(session, current_user, token_id)


@router.get("/positions")
async def positions(
    session: DbSession,
    current_user: RecruiterUser,
    status: str | None = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=50),
):
    return await McpService(session, current_user).positions(status, skip, limit)


@router.get("/groups/{group_id}")
async def group(group_id: UUID, session: DbSession, current_user: RecruiterUser):
    return await McpService(session, current_user).group(group_id)


@router.get("/candidates/{candidate_id}")
async def candidate(candidate_id: UUID, session: DbSession, current_user: RecruiterUser):
    return await McpService(session, current_user).candidate(candidate_id)


@router.get("/attention")
async def attention(
    session: DbSession,
    current_user: RecruiterUser,
    skip: int = Query(0, ge=0),
    limit: int = Query(5, ge=1, le=10),
):
    return await McpService(session, current_user).attention(skip, limit)


@router.post("/activity", status_code=204)
async def log_activity(data: ActivityCreate, request: Request, session: DbSession, current_user: RecruiterUser):
    token_id = getattr(request.state, "api_token_id", None)
    if not token_id:
        raise ForbiddenException("Only tokens write activity")
    session.add(
        McpActivity(
            organization_id=current_user.organization_id,
            user_id=current_user.id,
            token_id=token_id,
            tool=data.tool,
        )
    )
    await session.commit()


@router.post("/pending-actions", status_code=201)
async def create_pending_action(data: PendingCreate, session: DbSession, current_user: RecruiterUser):
    service = McpService(session, current_user)
    if data.kind == "note":
        if not (data.application_id and data.content):
            raise BadRequestException("A note needs an application and content")
        action = await service.draft_note(data.application_id, data.content)
    else:
        if not (data.group_id and data.stage and data.application_ids and data.decision):
            raise BadRequestException("A decision needs a group, stage, applications and a decision")
        action = await service.prepare_decision(
            data.group_id, data.stage, data.application_ids, data.decision, data.reason
        )
    return {"id": str(action.id), "status": action.status}


@router.get("/pending-actions")
async def pending_actions(session: DbSession, current_user: RecruiterUser):
    service = McpService(session, current_user)
    actions = await service.pending_actions()
    names = await service.names(actions)
    return [
        {
            "id": str(a.id),
            "kind": a.kind,
            "payload": a.payload,
            "candidates": [
                names.get(i, i)
                for i in a.payload.get("application_ids") or [a.payload.get("application_id")]
            ],
            "created_at": a.created_at.isoformat() + "Z",
        }
        for a in actions
    ]


@router.post("/pending-actions/{action_id}/confirm", status_code=204)
async def confirm_action(action_id: UUID, session: DbSession, current_user: RecruiterUser):
    await McpService(session, current_user).resolve(action_id, "confirmed")


@router.post("/pending-actions/{action_id}/discard", status_code=204)
async def discard_action(action_id: UUID, session: DbSession, current_user: RecruiterUser):
    await McpService(session, current_user).resolve(action_id, "discarded")
