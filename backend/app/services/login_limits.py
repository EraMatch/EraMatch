"""Limits on password attempts, counted in the database so every instance sees them."""
from contextlib import asynccontextmanager
from datetime import datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import delete, func
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.models import LoginAttempt

WINDOW = timedelta(minutes=15)
MAX_PER_ADDRESS = 5
MAX_PER_ACCOUNT = 20


async def count_attempt(session: AsyncSession, kind: str, name: str, ip: str | None = None) -> tuple[str, str]:
    """Count one attempt and refuse when there were too many. Returns the name and address as stored."""
    name, ip = name.strip().lower()[:255], (ip or "")[:64]
    attempt = LoginAttempt(kind=kind, name=name, ip=ip)
    session.add(attempt)
    await session.commit()

    same_account = (
        LoginAttempt.kind == kind,
        LoginAttempt.name == name,
        LoginAttempt.created_at > datetime.utcnow() - WINDOW,
    )

    async def count(*where) -> int:
        return (await session.execute(select(func.count()).select_from(LoginAttempt).where(*where))).scalar_one()

    if (
        await count(*same_account, LoginAttempt.ip == ip) > MAX_PER_ADDRESS
        or await count(*same_account) > MAX_PER_ACCOUNT
    ):
        await session.delete(attempt)
        await session.commit()
        raise HTTPException(
            status_code=429,
            detail="Too many attempts. Try again in 15 minutes.",
            headers={"Retry-After": str(int(WINDOW.total_seconds()))},
        )
    return name, ip


@asynccontextmanager
async def login_guard(session: AsyncSession, kind: str, name: str, ip: str | None = None):
    """Count the attempt before the password is checked; forget it on success."""
    name, ip = await count_attempt(session, kind, name, ip)

    yield

    await session.execute(
        delete(LoginAttempt).where(
            LoginAttempt.kind == kind, LoginAttempt.name == name, LoginAttempt.ip == ip
        )
    )
    await session.commit()
