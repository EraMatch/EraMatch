"""
Wakes the AI service, which scales to zero, and reports warming, ready or down.
"""
import asyncio
import logging
import time

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

WARMUP_SECONDS = 300
READY_FOR_SECONDS = 60
DOWN_FOR_SECONDS = 30
RETRY_SECONDS = 5

_state = "down"
_checked_at = float("-inf")
_task: asyncio.Task | None = None


async def _ping() -> bool:
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.get(f"{settings.AI_SERVICE_URL}/health")
        return response.status_code == 200
    except httpx.HTTPError:
        return False


async def _warm_up() -> None:
    global _state, _checked_at
    deadline = time.monotonic() + WARMUP_SECONDS
    ready = await _ping()
    while not ready and time.monotonic() < deadline:
        await asyncio.sleep(RETRY_SECONDS)
        ready = await _ping()
    _state, _checked_at = ("ready" if ready else "down"), time.monotonic()
    logger.info("AI service is %s", _state)


def wake() -> None:
    """Start a warm up in the background unless one is already running."""
    global _task
    if _task is None or _task.done():
        _task = asyncio.create_task(_warm_up())


def status() -> str:
    """Never blocks. A stale answer starts a new check."""
    if _task is not None and not _task.done():
        return "warming"
    fresh_for = READY_FOR_SECONDS if _state == "ready" else DOWN_FOR_SECONDS
    if time.monotonic() - _checked_at < fresh_for:
        return _state
    wake()
    return "warming"
