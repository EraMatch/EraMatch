"""
Fails jobs that stopped without finishing, so people can see it and retry.
"""
import logging
from datetime import datetime, timedelta

from sqlalchemy import func, update

from app.db.session import sync_session_factory
from app.models import CVIngestionJob, GitHubAnalysisJob, QAGProcessingJob, QuestionImportJob
from worker.celery_app import VISIBILITY_TIMEOUT, celery_app

logger = logging.getLogger(__name__)

# past the point where the broker would have delivered the job again
STUCK_AFTER = timedelta(seconds=VISIBILITY_TIMEOUT + 3600)
JOB_MODELS = (QuestionImportJob, GitHubAnalysisJob, QAGProcessingJob, CVIngestionJob)


@celery_app.task(name="worker.tasks.sweep.sweep_stuck_jobs")
def sweep_stuck_jobs() -> int:
    now = datetime.utcnow()
    swept = 0
    with sync_session_factory() as session:
        for model in JOB_MODELS:
            started = model.created_at
            if model is QAGProcessingJob:
                started = func.coalesce(model.started_at, model.created_at)
            result = session.execute(
                update(model)
                .where(model.status.in_(["pending", "processing"]), started < now - STUCK_AFTER)
                .values(status="failed", error_message="Stopped without finishing. Please retry.", completed_at=now)
            )
            swept += result.rowcount
        session.commit()
    if swept:
        logger.warning("[sweep] marked %d stuck job(s) as failed", swept)
    return swept
