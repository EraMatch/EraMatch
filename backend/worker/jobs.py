"""
Guards for jobs that the broker may deliver more than once.
"""
import functools
import inspect
import logging
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import text

from app.db.session import sync_engine, sync_session_factory
from app.models import DriveIngestionSchedule

logger = logging.getLogger(__name__)


@contextmanager
def single_flight(key: str):
    """True if no other worker holds this key. The lock goes away with the connection."""
    with sync_engine.connect() as conn:
        yield conn.execute(
            text("SELECT pg_try_advisory_xact_lock(hashtext(:key))"), {"key": key}
        ).scalar()


def _is_done(model, job_id: str) -> bool:
    with sync_session_factory() as session:
        job = session.get(model, UUID(job_id))
        return bool(job and job.status in ("completed", "cancelled"))


def run_once(model, arg: str = "job_id"):
    """Skip a job that already finished or is running on another worker."""
    def wrap(fn):
        signature = inspect.signature(fn)

        @functools.wraps(fn)
        def inner(*args, **kwargs):
            job_id = str(signature.bind(*args, **kwargs).arguments[arg])
            with single_flight(f"job:{job_id}") as free:
                if not free or _is_done(model, job_id):
                    logger.info("[jobs] skipping repeated job %s", job_id)
                    return None
                return fn(*args, **kwargs)
        return inner
    return wrap


def schedule_is_due(schedule_id: str) -> bool:
    """False when this run already happened and the next one was scheduled."""
    with sync_session_factory() as session:
        schedule = session.get(DriveIngestionSchedule, UUID(schedule_id))
        if not schedule or not schedule.next_run_at:
            return True
        next_run = schedule.next_run_at
        if next_run.tzinfo:
            next_run = next_run.astimezone(timezone.utc).replace(tzinfo=None)
        return next_run <= datetime.utcnow() + timedelta(minutes=1)
