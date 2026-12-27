"""
Authentication for the AI service.

Two kinds of caller:
- Trusted services (backend, Celery workers) send the shared key in X-Service-Key.
- Candidate browsers send a short-lived token issued by the backend. It only
  opens the proctoring endpoints.
"""
import hmac

import jwt
from fastapi import HTTPException, status
from starlette.requests import HTTPConnection

from config import settings

SERVICE_KEY_HEADER = "x-service-key"
TOKEN_AUDIENCE = "eramatch-ai-service"
PROCTORING_SCOPE = "proctoring"
WS_AUTH_PROTOCOL = "bearer"
MIN_KEY_LENGTH = 32


def ensure_configured() -> None:
    """Refuse to run without a usable key instead of silently accepting everyone."""
    if len(settings.AI_SERVICE_KEY) < MIN_KEY_LENGTH:
        raise RuntimeError(
            f"AI_SERVICE_KEY must be set to at least {MIN_KEY_LENGTH} characters. "
            "Generate one with: openssl rand -hex 32"
        )


def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated"
    )


def _has_service_key(connection: HTTPConnection) -> bool:
    ensure_configured()
    provided = connection.headers.get(SERVICE_KEY_HEADER, "")
    return hmac.compare_digest(
        provided.encode("utf-8"), settings.AI_SERVICE_KEY.encode("utf-8")
    )


def _client_token(connection: HTTPConnection) -> str:
    scheme, _, token = connection.headers.get("authorization", "").partition(" ")
    if scheme.lower() == "bearer":
        return token.strip()

    # Browsers cannot set headers on a WebSocket, so the token is sent as the
    # second subprotocol. This keeps it out of URLs and access logs.
    protocols = [
        p.strip()
        for p in connection.headers.get("sec-websocket-protocol", "").split(",")
    ]
    if len(protocols) == 2 and protocols[0] == WS_AUTH_PROTOCOL:
        return protocols[1]
    return ""


async def require_service(connection: HTTPConnection) -> None:
    """Allow trusted services only."""
    if not _has_service_key(connection):
        raise _unauthorized()


async def require_proctoring_client(connection: HTTPConnection) -> None:
    """Allow trusted services, or a candidate holding a proctoring token."""
    if _has_service_key(connection):
        return
    try:
        payload = jwt.decode(
            _client_token(connection),
            settings.AI_SERVICE_KEY,
            algorithms=["HS256"],
            audience=TOKEN_AUDIENCE,
            options={"require": ["exp", "sub", "aud"]},
        )
    except jwt.PyJWTError:
        raise _unauthorized()
    if payload.get("scope") != PROCTORING_SCOPE:
        raise _unauthorized()
