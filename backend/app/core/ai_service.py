"""
Credentials for calling the AI service.
"""
import hmac
from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import Header
from jose import jwt

from app.core.config import settings
from app.core.exceptions import UnauthorizedException

SERVICE_KEY_HEADER = "X-Service-Key"
TOKEN_AUDIENCE = "eramatch-ai-service"
PROCTORING_SCOPE = "proctoring"
PROCTORING_TOKEN_TTL_SECONDS = 15 * 60
MIN_KEY_LENGTH = 32


def get_service_key() -> str:
    """Return the shared key, or fail loudly if it was never configured."""
    if len(settings.AI_SERVICE_KEY) < MIN_KEY_LENGTH:
        raise RuntimeError(
            f"AI_SERVICE_KEY must be set to at least {MIN_KEY_LENGTH} characters. "
            "Generate one with: openssl rand -hex 32"
        )
    return settings.AI_SERVICE_KEY


def ai_service_headers(organization_id=None) -> dict[str, str]:
    """Headers for backend and worker calls to the AI service."""
    headers = {SERVICE_KEY_HEADER: get_service_key()}
    # picks the organization's ai settings. take it from the record, not the request
    if organization_id:
        headers["X-Organization-Id"] = str(organization_id)
    return headers


def create_proctoring_token(candidate_id: UUID | str) -> str:
    """Short-lived token that lets a candidate's browser use proctoring only."""
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {
            "sub": str(candidate_id),
            "aud": TOKEN_AUDIENCE,
            "scope": PROCTORING_SCOPE,
            "iat": now,
            "exp": now + timedelta(seconds=PROCTORING_TOKEN_TTL_SECONDS),
        },
        get_service_key(),
        algorithm="HS256",
    )


async def verify_service_key(x_service_key: str = Header("")) -> None:
    """Dependency for backend endpoints that only our own services may call."""
    if not hmac.compare_digest(
        x_service_key.encode("utf-8"), get_service_key().encode("utf-8")
    ):
        raise UnauthorizedException("Invalid service key")
