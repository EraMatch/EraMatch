"""
Personal access tokens for assistants. A token acts as its owner, but only on the
routes listed here. Every other route rejects it.
"""
import hashlib
import re
import secrets
from datetime import datetime, timedelta
from uuid import UUID

from fastapi import Request
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.core.config import settings
from app.core.exceptions import ForbiddenException, NotFoundException, UnauthorizedException
from app.models import ApiToken, Organization, User

PREFIX = "emt_"
_ID = r"[0-9a-fA-F-]{36}"

# (method, path under the api prefix, scope needed)
ALLOWED_ROUTES = [
    ("GET", r"/recruiter/candidates", "read"),
    ("GET", r"/recruiter/mcp/positions", "read"),
    ("GET", rf"/recruiter/mcp/candidates/{_ID}", "read"),
    ("GET", r"/recruiter/mcp/attention", "read"),
    ("GET", rf"/recruiter/mcp/groups/{_ID}", "read"),
    ("GET", rf"/recruiter/groups/{_ID}/results", "read"),
    ("POST", r"/recruiter/mcp/activity", "read"),
    ("POST", r"/recruiter/mcp/pending-actions", "decide"),
]


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def required_scope(method: str, path: str) -> str | None:
    """scope a token needs for this request, or None when tokens may not call it"""
    for allowed_method, pattern, scope in ALLOWED_ROUTES:
        if method == allowed_method and re.fullmatch(settings.API_V1_STR + pattern, path):
            return scope
    return None


async def create_token(session: AsyncSession, user: User, name: str, scope: str, days: int) -> tuple[ApiToken, str]:
    token = PREFIX + secrets.token_urlsafe(32)
    row = ApiToken(
        organization_id=user.organization_id,
        user_id=user.id,
        name=name,
        token_hash=hash_token(token),
        scope=scope,
        expires_at=datetime.utcnow() + timedelta(days=days),
    )
    session.add(row)
    await session.commit()
    return row, token


async def list_tokens(session: AsyncSession, user: User) -> list[ApiToken]:
    result = await session.execute(
        select(ApiToken)
        .where(ApiToken.user_id == user.id, ApiToken.organization_id == user.organization_id)
        .order_by(ApiToken.created_at.desc())
    )
    return list(result.scalars().all())


async def revoke_token(session: AsyncSession, user: User, token_id: UUID) -> None:
    row = await session.get(ApiToken, token_id)
    if not row or row.user_id != user.id or row.organization_id != user.organization_id:
        raise NotFoundException("Token not found")
    row.revoked_at = row.revoked_at or datetime.utcnow()
    session.add(row)
    await session.commit()


async def _owner(session: AsyncSession, row: ApiToken) -> User | None:
    if row.user_id == row.organization_id:  # organization admin login
        org = await session.get(Organization, row.organization_id)
        if not org or org.is_deleted:
            return None
        return User(
            id=org.id,
            organization_id=org.id,
            email=org.admin_email,
            password_hash=org.admin_password_hash,
            first_name=org.organization_name,
            last_name="",
            role="admin",
            status="active",
        )
    user = await session.get(User, row.user_id)
    if not user or user.is_deleted or user.organization_id != row.organization_id:
        return None
    if str(user.status).lower() != "active":
        return None
    user.status = "active"
    return user


async def authenticate(session: AsyncSession, token: str, request: Request) -> User:
    result = await session.execute(select(ApiToken).where(ApiToken.token_hash == hash_token(token)))
    row = result.scalars().first()
    now = datetime.utcnow()
    if not row or row.revoked_at or row.expires_at <= now:
        raise UnauthorizedException("Invalid, expired or revoked token")

    scope = required_scope(request.method, request.url.path)
    if scope is None:
        raise ForbiddenException("This token cannot call this route")
    if scope == "decide" and row.scope != "decide":
        raise ForbiddenException("This token is read only")

    row.last_used_at = now
    session.add(row)
    await session.commit()
    await session.refresh(row)

    user = await _owner(session, row)
    if not user:
        raise UnauthorizedException("Token owner is not active")
    request.state.api_token_id = row.id
    return user
