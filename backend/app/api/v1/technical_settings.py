"""
AI settings for technical admins.

Reading needs the technical_admin permission. Testing and changing also need a
short-lived token from re-entering the password. Org admins grant the permission.
"""
from datetime import timedelta
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlmodel import select

from app.api.deps import AdminUser, DbSession, RecruiterUser
from app.core.ai_service import verify_service_key
from app.core.exceptions import ForbiddenException, NotFoundException
from app.core.security import create_access_token, decode_token, verify_password
from app.models import OrganizationUser, User, UserPermission
from app.schemas.ai_settings import AISettings, ApplyRequest, GrantRequest, ModelChoice, UnlockRequest
from app.services import ai_settings as service
from app.services.login_limits import login_guard

router = APIRouter(prefix="/technical-settings", tags=["Technical Settings"])
internal_router = APIRouter(prefix="/internal", tags=["Internal"])

ELEVATED_TTL = timedelta(minutes=5)


async def _has_permission(session: DbSession, user: User) -> bool:
    if user.role == "admin":  # the org account grants the permission, it does not hold it
        return False
    result = await session.execute(
        select(UserPermission.technical_admin).where(UserPermission.user_id == user.id)
    )
    return result.scalar_one_or_none() is True


async def require_technical_admin(session: DbSession, user: RecruiterUser) -> User:
    if not await _has_permission(session, user):
        raise ForbiddenException("Technical admin permission required")
    return user


TechnicalAdmin = Annotated[User, Depends(require_technical_admin)]


async def require_elevated(user: TechnicalAdmin, x_elevated_token: str = Header("")) -> User:
    payload = decode_token(x_elevated_token) or {}
    if payload.get("type") != "elevated" or payload.get("sub") != str(user.id):
        raise ForbiddenException("Enter your password again")
    return user


Elevated = Annotated[User, Depends(require_elevated)]


@router.get("/access")
async def access(session: DbSession, user: RecruiterUser):
    return {"allowed": await _has_permission(session, user)}


@router.post("/unlock")
async def unlock(data: UnlockRequest, session: DbSession, user: TechnicalAdmin, request: Request):
    async with login_guard(session, "unlock", user.email, request.client.host):
        if not verify_password(data.password, user.password_hash):
            # not a 401, which would sign the user out
            raise HTTPException(status_code=403, detail="Wrong password")
    token = create_access_token(user.id, ELEVATED_TTL, extra_data={"type": "elevated"})
    return {"token": token, "expires_in": int(ELEVATED_TTL.total_seconds())}


@router.get("")
async def read_settings(session: DbSession, user: TechnicalAdmin):
    settings = await service.load(session, user.organization_id)
    return {
        "settings": settings,
        "not_served": service.not_served(settings, await service.served_models()),
        "version": await service.current_version(session, user.organization_id),
        "options": service.OPTIONS,
        "keys": await service.key_status(),
        "defaults": await service.default_models(),
    }


@router.post("/test")
async def test_model(data: ModelChoice, user: Elevated):
    return await service.test_model(data.provider, data.model)


@router.post("/preview")
async def preview(data: AISettings, session: DbSession, user: Elevated):
    before = await service.load(session, user.organization_id)
    return {"changes": service.diff(before, service.dump(data))}


@router.post("/apply")
async def apply(data: ApplyRequest, session: DbSession, user: Elevated):
    organization_id, user_id = user.organization_id, user.id
    new = service.dump(data.settings)
    before = await service.load(session, organization_id)
    if not service.diff(before, new):
        raise HTTPException(status_code=422, detail="Nothing to change")

    warnings = await service.check_served(before, new)
    for provider, model in sorted(service.models_to_test(before, new)):
        result = await service.test_model(provider, model)
        if not result["ok"]:
            raise HTTPException(
                status_code=422, detail=f"{provider} {model} failed its test: {result['message']}"
            )

    await service.lock(session, organization_id)
    if data.version != await service.current_version(session, organization_id):
        raise HTTPException(status_code=409, detail="Settings were changed by someone else. Reload and try again.")
    change = await service.save(session, organization_id, user_id, new, "apply")
    return {"version": str(change.id), "settings": change.after, "warnings": warnings}


@router.get("/history")
async def read_history(session: DbSession, user: TechnicalAdmin):
    changes = await service.history(session, user.organization_id)
    result = await session.execute(
        select(OrganizationUser).where(OrganizationUser.organization_id == user.organization_id)
    )
    names = {u.id: f"{u.first_name} {u.last_name}".strip() for u in result.scalars().all()}
    return [
        {
            "id": str(c.id),
            "action": c.action,
            "updated_by": names.get(c.updated_by, "Unknown"),
            "updated_at": c.updated_at.isoformat() + "Z",
            "changes": service.diff(c.before, c.after),
        }
        for c in changes
    ]


@router.post("/rollback/{change_id}")
async def rollback(change_id: UUID, session: DbSession, user: Elevated):
    """Put the settings back to how they were before one change."""
    organization_id, user_id = user.organization_id, user.id
    changes = await service.history(session, organization_id, limit=1000)
    target = next((c for c in changes if c.id == change_id), None)
    if not target:
        raise NotFoundException("Change not found")
    await service.lock(session, organization_id)
    try:
        previous = service.dump(AISettings.model_validate(target.before))
    except ValueError:
        raise HTTPException(status_code=422, detail="Those settings are no longer allowed")
    warnings = await service.check_served(await service.load(session, organization_id), previous)
    change = await service.save(session, organization_id, user_id, previous, "rollback")
    return {"version": str(change.id), "settings": change.after, "warnings": warnings}


@router.get("/grants")
async def list_grants(session: DbSession, admin: AdminUser):
    result = await session.execute(
        select(OrganizationUser, UserPermission.technical_admin)
        .outerjoin(UserPermission, UserPermission.user_id == OrganizationUser.id)
        .where(
            OrganizationUser.organization_id == admin.organization_id,
            OrganizationUser.is_deleted == False,
        )
        .order_by(OrganizationUser.email)
    )
    return [
        {
            "user_id": str(u.id),
            "name": f"{u.first_name} {u.last_name}".strip(),
            "email": u.email,
            "role": u.role,
            "granted": bool(granted),
        }
        for u, granted in result.all()
    ]


@router.put("/grants/{user_id}")
async def set_grant(user_id: UUID, data: GrantRequest, session: DbSession, admin: AdminUser):
    user = await session.get(OrganizationUser, user_id)
    if not user or user.organization_id != admin.organization_id or user.is_deleted:
        raise NotFoundException("User not found")
    result = await session.execute(select(UserPermission).where(UserPermission.user_id == user_id))
    permission = result.scalar_one_or_none() or UserPermission(user_id=user_id)
    permission.technical_admin = data.granted
    session.add(permission)
    await session.commit()
    return {"user_id": str(user_id), "granted": data.granted}


@internal_router.get("/ai-settings", dependencies=[Depends(verify_service_key)])
async def internal_ai_settings(organization_id: UUID, session: DbSession):
    return await service.load(session, organization_id)
