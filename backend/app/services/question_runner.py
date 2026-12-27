"""thin adapter over app.services.code_runner.

returns (status, outputs) or None when there is no runner to verify with.
"""

import asyncio
import inspect
import logging

logger = logging.getLogger(__name__)


def run(language: str, source: str, cases: list[dict], config: dict) -> tuple[str, list] | None:
    try:
        from app.services import code_runner
    except ImportError:
        return None
    limits = {"time_limit": config.get("time_limit"), "memory_limit": config.get("memory_limit")}
    try:
        result = code_runner.run(language, source, cases, limits)
        if inspect.isawaitable(result):
            result = asyncio.run(result)
    except Exception:
        logger.exception("code runner failed")
        return "sandbox_error", []
    return result.status, list(result.outputs or [])
