"""candidate recording consent and admin retention settings"""

from datetime import datetime

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.core.actor import person_id
from app.api.deps import AdminUser, CurrentCandidate, DbSession
from app.models import RetentionPolicy
from app.services import consent

router = APIRouter(tags=["Consent and retention"])


class ConsentResponse(BaseModel):
    version: str
    text: list[str]
    accepted: bool
    accepted_at: datetime | None = None


class ConsentRequest(BaseModel):
    version: str


class RetentionSettings(BaseModel):
    days: int | None = None
    enabled: bool = False
    updated_at: datetime | None = None


class RetentionUpdate(BaseModel):
    days: int = Field(ge=1, le=3650)
    enabled: bool


def _consent_response(record) -> ConsentResponse:
    return ConsentResponse(
        version=consent.CONSENT_VERSION,
        text=consent.CONSENT_TEXT,
        accepted=record is not None,
        accepted_at=record.accepted_at if record else None,
    )


async def require_consent(candidate: CurrentCandidate, session: DbSession) -> None:
    """for routes that start a recorded stage or receive what it recorded"""
    if not await consent.get_consent(session, candidate.candidate_id):
        raise HTTPException(status_code=403, detail="Recording consent is required")


@router.get("/candidate/consent", response_model=ConsentResponse)
async def read_consent(candidate: CurrentCandidate, session: DbSession):
    return _consent_response(await consent.get_consent(session, candidate.candidate_id))


@router.post("/candidate/consent", response_model=ConsentResponse)
async def accept_consent(request: ConsentRequest, candidate: CurrentCandidate, session: DbSession):
    if request.version != consent.CONSENT_VERSION:
        raise HTTPException(status_code=409, detail="The consent text changed. Reload and read it again.")
    return _consent_response(await consent.give_consent(session, candidate))


@router.get("/admin/retention", response_model=RetentionSettings)
async def read_retention(admin: AdminUser, session: DbSession):
    policy = await session.get(RetentionPolicy, admin.organization_id)
    if not policy:
        return RetentionSettings()
    return RetentionSettings(days=policy.days, enabled=policy.enabled, updated_at=policy.updated_at)


@router.put("/admin/retention", response_model=RetentionSettings)
async def update_retention(request: RetentionUpdate, admin: AdminUser, session: DbSession):
    policy = await session.get(RetentionPolicy, admin.organization_id) or RetentionPolicy(
        organization_id=admin.organization_id, days=request.days
    )
    policy.days = request.days
    policy.enabled = request.enabled
    policy.updated_by = person_id(admin)
    policy.updated_at = datetime.utcnow()
    session.add(policy)
    await session.commit()
    return RetentionSettings(days=request.days, enabled=request.enabled, updated_at=policy.updated_at)


@router.get("/admin/retention/preview")
async def preview_retention(days: int, admin: AdminUser, session: DbSession):
    """what a cleanup with this period would remove right now. deletes nothing"""
    if not 1 <= days <= 3650:
        raise HTTPException(status_code=422, detail="Days must be between 1 and 3650")
    return await consent.purge_expired(session, admin.organization_id, days, dry_run=True)
