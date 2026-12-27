from contextlib import contextmanager
from datetime import datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy.dialects import postgresql

from worker import jobs
from worker.celery_app import VISIBILITY_TIMEOUT, celery_app
from worker.tasks import sweep


def registered():
    celery_app.loader.import_default_modules()
    return {name: task for name, task in celery_app.tasks.items() if not name.startswith("celery.")}


def queue_of(name):
    return celery_app.amqp.router.route({}, name)["queue"].name


def test_jobs_survive_a_dead_worker():
    conf = celery_app.conf
    assert conf.task_acks_late and conf.task_reject_on_worker_lost
    longest = max([task.time_limit or conf.task_time_limit for task in registered().values()])
    assert conf.broker_transport_options["visibility_timeout"] == VISIBILITY_TIMEOUT > longest


def test_quick_and_slow_queues():
    registered()
    assert queue_of("cv_parsing.persist_parsed_data") == "quick"
    for name in ("qag.generate_position_qag", "worker.tasks.video.compress_recordings",
                 "cv_ingestion.process_zip", "question_import.run"):
        assert queue_of(name) == "slow"


def test_refactor_task_is_registered():
    name = "worker.tasks.question_refactor.refactor_questions_batch"
    assert name in registered()
    assert queue_of(name) == "slow"


@pytest.mark.parametrize("status, free, expected", [
    ("pending", True, ["ran"]),
    ("processing", True, ["ran"]),  # redelivered after its worker died
    ("failed", True, ["ran"]),
    ("completed", True, []),
    ("cancelled", True, []),
    ("processing", False, []),  # another worker is on it
])
def test_a_job_delivered_twice_runs_once(monkeypatch, status, free, expected):
    @contextmanager
    def lock(key):
        yield free

    @contextmanager
    def session():
        yield SimpleNamespace(get=lambda model, key: SimpleNamespace(status=status))

    monkeypatch.setattr(jobs, "single_flight", lock)
    monkeypatch.setattr(jobs, "sync_session_factory", session)
    calls = []

    @jobs.run_once(object)
    def task(self, job_id):
        calls.append("ran")

    task(None, str(uuid4()))
    assert calls == expected


@pytest.mark.parametrize("offset, due", [(timedelta(days=1), False), (timedelta(minutes=-5), True)])
def test_drive_run_is_skipped_once_the_next_one_is_scheduled(monkeypatch, offset, due):
    @contextmanager
    def session():
        schedule = SimpleNamespace(next_run_at=datetime.utcnow() + offset)
        yield SimpleNamespace(get=lambda model, key: schedule)

    monkeypatch.setattr(jobs, "sync_session_factory", session)
    assert jobs.schedule_is_due(str(uuid4())) is due


def test_sweep_fails_only_old_unfinished_jobs(monkeypatch):
    statements = []

    class Session:
        def execute(self, statement):
            statements.append(statement.compile(dialect=postgresql.dialect()))
            return SimpleNamespace(rowcount=1)

        def commit(self):
            pass

    @contextmanager
    def session():
        yield Session()

    monkeypatch.setattr(sweep, "sync_session_factory", session)
    assert sweep.sweep_stuck_jobs() == len(sweep.JOB_MODELS)
    for compiled in statements:
        sql, params = str(compiled), compiled.params
        assert "status IN" in sql and "created_at" in sql
        assert params["status"] == "failed"
        cutoff = next(v for k, v in params.items() if isinstance(v, datetime) and k != "completed_at")
        assert datetime.utcnow() - cutoff > timedelta(seconds=VISIBILITY_TIMEOUT)
