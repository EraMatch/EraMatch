"""
Celery application configuration.
"""
from celery import Celery

from app.core.config import settings

# longer than the longest task, or the broker hands a running job to a second worker
VISIBILITY_TIMEOUT = 2 * 60 * 60

# long jobs have their own queue so they never hold up short ones
SLOW_TASKS = (
    "worker.tasks.video.*",
    "worker.tasks.question_refactor.*",
    "question_import.*",
    "qag.*",
    "github_analysis.*",
    "cv_ingestion.process_zip",
    "cv_ingestion.run_drive_sync",
)

celery_app = Celery(
    "eramatch",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
    include=[
        "worker.tasks.video", 
        "worker.tasks.question_import", 
        "worker.tasks.question_refactor",
        "worker.tasks.github_analysis",
        "worker.tasks.cv_ingestion",
        "worker.tasks.cv_parsing",
        "worker.tasks.qag",
        "worker.tasks.question_refactor",
        "worker.tasks.sweep",
        "worker.tasks.retention",
    ],
)

# Celery configuration
celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    task_time_limit=600,  # 10 minutes max per task
    worker_prefetch_multiplier=1,
    # a job is removed from the queue only after it finishes
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    broker_transport_options={"visibility_timeout": VISIBILITY_TIMEOUT},
    task_default_queue="quick",
    task_routes={name: {"queue": "slow"} for name in SLOW_TASKS},
    # needs `celery beat` (or `worker -B`) to fire
    beat_schedule={
        "sweep-stuck-jobs": {"task": "worker.tasks.sweep.sweep_stuck_jobs", "schedule": 600},
        "retention-cleanup": {"task": "worker.tasks.retention.cleanup_expired_data", "schedule": 86400.0},
    },
)

from celery.signals import worker_ready

@worker_ready.connect
def recover_on_startup(sender, **kwargs):
    """Pick up missed Drive syncs and stuck jobs when the quick worker starts."""
    if "quick" not in sender.app.amqp.queues.consume_from:
        return
    from worker.tasks.cv_ingestion import recover_missed_schedules
    from worker.tasks.sweep import sweep_stuck_jobs
    recover_missed_schedules.delay()
    sweep_stuck_jobs.delay()
