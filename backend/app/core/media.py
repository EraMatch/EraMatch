"""Short-lived signed links for uploaded files (CVs and recordings) under /static."""
import hashlib
import hmac
import posixpath
import time
from urllib.parse import parse_qs, quote

from starlette.exceptions import HTTPException
from starlette.staticfiles import StaticFiles

from app.core.config import settings

PREFIX = "/static/"
LINK_TTL = 30 * 60
WORKER_LINK_TTL = 24 * 60 * 60  # processing can wait in a queue
_STEP = 5 * 60  # links made close together are identical, so players do not reload


def _signature(path: str, expires: int) -> str:
    message = f"media\n{path}\n{expires}".encode()
    return hmac.new(settings.SECRET_KEY.encode(), message, hashlib.sha256).hexdigest()


def sign_media(url: str | None, ttl: int = LINK_TTL) -> str | None:
    """Add an expiry and signature to our own file urls. Other urls are unchanged.

    Call only after checking that the caller may see the file.
    """
    if not url:
        return url
    base, found, path = url.partition(PREFIX)
    if not found or base not in ("", settings.BACKEND_URL.rstrip("/")):
        return url
    path = posixpath.normpath(path.split("?")[0])
    expires = (int(time.time() + ttl) // _STEP + 1) * _STEP
    return f"{base}{PREFIX}{quote(path)}?exp={expires}&sig={_signature(path, expires)}"


class SignedStaticFiles(StaticFiles):
    """Static files that are only served through a link from sign_media."""

    async def get_response(self, path, scope):
        query = parse_qs(scope.get("query_string", b"").decode("latin-1"))
        try:
            expires = int(query["exp"][0])
            given = query["sig"][0].encode()
        except (KeyError, ValueError):
            raise HTTPException(403, "Link is missing or invalid")
        wanted = _signature(path.replace("\\", "/"), expires).encode()
        if not hmac.compare_digest(given, wanted) or expires < time.time():
            raise HTTPException(403, "Link has expired or is invalid")
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "private, max-age=300"
        return response
