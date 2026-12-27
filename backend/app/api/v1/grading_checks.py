"""
the checks ai grades against. a recruiter drafts them, then approves.

  GET  /recruiter/grading/checks?question_text=     versions for a question
  POST /recruiter/grading/checks/generate           new draft, from ai or by hand
  POST /recruiter/grading/checks/{id}/approve       approve a draft, edits allowed
  POST /recruiter/grading/checks/status             where each question of a list or stage stands
"""
from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlmodel import select

from app.core.actor import person_id
from app.api.deps import DbSession, RecruiterUser
from app.integrations import llm
from app.models import GradingCheckSet, GroupStageConfig
from app.services.grading import questions, store
from app.services.grading.engine import validate_checks
from app.services.group import GroupService

router = APIRouter(prefix="/recruiter/grading/checks", tags=["Grading checks"])


class GenerateChecksRequest(BaseModel):
    question_text: str = Field(min_length=3)
    rubric: str | None = None
    reference_answer: str | None = None
    checks: list[dict] | None = None  # written by hand, skips the model


class ApproveChecksRequest(BaseModel):
    checks: list[dict] | None = None


class StatusRequest(BaseModel):
    question_texts: list[str] | None = Field(default=None, max_length=500)
    stage_id: UUID | None = None


async def _saved(session, organization_id, check_set_id):
    rows = await store.named(session, organization_id, GradingCheckSet.check_set_id == check_set_id)
    return rows[0]


@router.get("")
async def list_checks(current_user: RecruiterUser, session: DbSession, question_text: str = Query(min_length=3)):
    key = store.question_hash(question_text)
    return await store.named(session, current_user.organization_id, GradingCheckSet.question_hash == key)


@router.post("/status")
async def check_status(request: StatusRequest, current_user: RecruiterUser, session: DbSession):
    if (request.stage_id is None) == (request.question_texts is None):
        raise HTTPException(422, "Send question_texts or stage_id")
    if request.stage_id is None:
        asked = [{"question_text": t} for t in request.question_texts if t.strip()]
    else:
        query = select(GroupStageConfig).where(
            GroupStageConfig.stage_id == request.stage_id,
            GroupStageConfig.organization_id == current_user.organization_id,
        )
        stage = (await session.execute(query)).scalars().first()
        if not stage:
            raise HTTPException(404, "Stage not found")
        await GroupService(session, current_user)._get_group(stage.group_id)
        asked = await questions.of_stage(session, stage)
    return await store.statuses(session, current_user.organization_id, asked)


@router.post("/generate", status_code=201)
async def generate_checks(request: GenerateChecksRequest, current_user: RecruiterUser, session: DbSession):
    organization_id, user_id = current_user.organization_id, person_id(current_user)
    latest = (
        await session.execute(store.versions_query(organization_id, request.question_text).limit(1))
    ).scalars().first()
    version = latest.version + 1 if latest else 1
    await session.commit()  # no open transaction while the model works

    checks, model = request.checks, None
    if checks is None:
        try:
            reply = await llm.complete(
                "question_generation",
                store.generation_messages(request.question_text, request.rubric, request.reference_answer),
                schema=store.CHECKS_SCHEMA,
                organization_id=organization_id,
                temperature=0.2,
                prompt_version="checks-v1",
            )
        except llm.AIUnavailable:
            raise HTTPException(503, "The AI service is not available. Write the checks by hand or retry.")
        except llm.AIInvalidOutput:
            raise HTTPException(502, "The model did not return usable checks. Retry or write them by hand.")
        checks, model = reply["data"]["checks"], f"{reply['provider']}:{reply['model']}"
    try:
        checks = validate_checks(checks)
    except (ValueError, TypeError, AttributeError) as exc:
        raise HTTPException(422 if request.checks is not None else 502, str(exc))

    row = GradingCheckSet(
        organization_id=organization_id,
        question_hash=store.question_hash(request.question_text),
        question_text=request.question_text,
        version=version,
        checks=checks,
        model=model,
        prompt_version="checks-v1" if model else None,
        created_by_user_id=user_id,
    )
    check_set_id = row.check_set_id
    session.add(row)
    try:
        await session.commit()
    except IntegrityError:
        raise HTTPException(409, "Another draft was just saved for this question. Retry.")
    return await _saved(session, organization_id, check_set_id)


@router.post("/{check_set_id}/approve")
async def approve_checks(
    check_set_id: UUID, request: ApproveChecksRequest, current_user: RecruiterUser, session: DbSession
):
    query = select(GradingCheckSet).where(
        GradingCheckSet.check_set_id == check_set_id,
        GradingCheckSet.organization_id == current_user.organization_id,
    )
    row = (await session.execute(query.with_for_update())).scalars().first()
    if not row:
        raise HTTPException(404, "Check set not found")
    if row.status != "draft":
        raise HTTPException(409, "Approved checks cannot be changed. Create a new version.")
    try:
        row.checks = validate_checks(request.checks if request.checks is not None else row.checks)
    except (ValueError, TypeError, AttributeError) as exc:
        raise HTTPException(422, str(exc))
    organization_id = current_user.organization_id
    row.status = "approved"
    row.approved_by_user_id = person_id(current_user)
    row.approved_at = datetime.utcnow()
    session.add(row)
    await session.commit()
    return await _saved(session, organization_id, check_set_id)
