"""daily cleanup of expired recordings for organizations that turned it on"""

import asyncio
import logging

from worker.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(name="worker.tasks.retention.cleanup_expired_data")
def cleanup_expired_data(dry_run: bool = False) -> list[dict]:
    from app.db.session import async_session_factory, engine
    from app.services.consent import run_retention

    async def run():
        try:
            async with async_session_factory() as session:
                return await run_retention(session, dry_run=dry_run)
        finally:
            await engine.dispose()

    reports = asyncio.run(run())
    logger.info("retention cleanup: %s", reports)
    return reports
