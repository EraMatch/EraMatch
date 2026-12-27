"""hands a grading outcome to the results service, which owns the writing."""
import logging

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import settings

logger = logging.getLogger(__name__)


async def record_grading(application_id, stage_id, status, score=None, error=None, meta=None, session=None):
    try:
        from app.services import results
    except ImportError:
        logger.warning("results service missing, %s for application %s not recorded", status, application_id)
        return
    if session is not None:
        await results.record_grading(session, application_id, stage_id, status, score, error, meta)
        return
    # worker threads have no session and run their own event loop
    engine = create_async_engine(settings.DATABASE_URL, poolclass=NullPool)
    try:
        async with AsyncSession(engine) as own:
            await results.record_grading(own, application_id, stage_id, status, score, error, meta)
            await own.commit()
    finally:
        await engine.dispose()
