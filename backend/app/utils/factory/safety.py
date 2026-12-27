"""refuse to write anywhere that could be production."""

import os
from urllib.parse import parse_qs, urlsplit

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


class UnsafeTarget(RuntimeError):
    pass


def db_host(url: str) -> str:
    parts = urlsplit(url)
    # libpq lets ?host= override the netloc
    return (parse_qs(parts.query).get("host") or [parts.hostname or ""])[0]


def is_local(url: str) -> bool:
    host = db_host(url)
    return host in LOCAL_HOSTS or host.startswith("/")


def ensure_safe(url: str, allow_remote: bool = False, env=os.environ) -> None:
    if not url:
        raise UnsafeTarget("DATABASE_URL is not set")
    for name in ("APP_ENV", "ENVIRONMENT", "ENV"):
        if env.get(name, "").lower() in {"prod", "production"}:
            raise UnsafeTarget(f"{name} says production")
    if is_local(url):
        return
    if not (allow_remote and env.get("FACTORY_NON_PRODUCTION") == "1"):
        raise UnsafeTarget(
            "database host is not local; needs --allow-remote and FACTORY_NON_PRODUCTION=1"
        )
    if not env.get("FACTORY_PASSWORD"):
        raise UnsafeTarget("set FACTORY_PASSWORD for a non-local database")
