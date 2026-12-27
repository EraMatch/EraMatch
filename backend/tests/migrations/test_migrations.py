"""
Migration tests against a real, throwaway PostgreSQL server.

Set MIGRATION_TEST_SERVER, for example postgresql://test:test@localhost:5432
Each test creates its own database and drops it afterwards.
"""
import os
import threading
import uuid

import pytest
from alembic import command
from sqlalchemy import create_engine, inspect, text
from sqlmodel import SQLModel

SERVER = os.getenv("MIGRATION_TEST_SERVER")
if not SERVER:
    pytest.skip("MIGRATION_TEST_SERVER is not set", allow_module_level=True)

import app.models  # noqa: E402,F401
from app.core.config import settings  # noqa: E402
from app.db import migrations  # noqa: E402


@pytest.fixture
def database(monkeypatch):
    name = f"em_{uuid.uuid4().hex[:10]}"
    admin = create_engine(f"{SERVER}/postgres", isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f"CREATE DATABASE {name}"))
    monkeypatch.setattr(
        settings, "DATABASE_URL", f"{SERVER}/{name}".replace("postgresql://", "postgresql+asyncpg://")
    )
    engine = create_engine(f"{SERVER}/{name}")
    yield engine
    engine.dispose()
    with admin.connect() as connection:
        connection.execute(text(f"DROP DATABASE {name} WITH (FORCE)"))
    admin.dispose()


def check(engine):
    with engine.connect() as connection:
        migrations.ensure_up_to_date(connection)


def test_new_database_reaches_head_and_matches_models(database):
    with pytest.raises(migrations.MigrationError):
        check(database)
    migrations.upgrade()
    check(database)
    command.check(migrations.alembic_config())


def test_existing_database_needs_explicit_adoption(database):
    SQLModel.metadata.create_all(database)
    with pytest.raises(migrations.MigrationError, match="--adopt"):
        migrations.upgrade()
    assert not inspect(database).has_table("alembic_version")


def test_adoption_restores_missing_columns_and_keeps_data(database):
    SQLModel.metadata.create_all(database)
    with database.begin() as connection:
        connection.execute(text("ALTER TABLE cv_analysis DROP COLUMN github_profile"))
        connection.execute(
            text(
                "INSERT INTO subscription_plans (plan_id, name, monthly_price, created_at) "
                "VALUES (gen_random_uuid(), 'kept', 1, now())"
            )
        )
    migrations.upgrade(adopt=True)
    columns = {c["name"] for c in inspect(database).get_columns("cv_analysis")}
    assert "github_profile" in columns
    with database.connect() as connection:
        assert connection.scalar(text("SELECT name FROM subscription_plans")) == "kept"
    command.check(migrations.alembic_config())


def test_second_deploy_waits_for_the_first(database):
    done = threading.Event()
    with database.connect() as holder:
        holder.execute(text("SELECT pg_advisory_lock(:id)"), {"id": migrations.LOCK_ID})
        worker = threading.Thread(target=lambda: (migrations.upgrade(), done.set()))
        worker.start()
        assert not done.wait(1.5)
        holder.execute(text("SELECT pg_advisory_unlock(:id)"), {"id": migrations.LOCK_ID})
        assert done.wait(30)
        worker.join()
    check(database)


def test_existing_results_are_kept_with_unknown_origin(database):
    config = migrations.alembic_config()
    command.upgrade(config, "0002")
    ids = {k: str(uuid.uuid4()) for k in ("org", "project", "position", "group", "s1", "s2")}
    # name: (application status, stage status, score, passed, has next stage)
    people = {
        "moved": ("screening", "completed", 82, True, True),
        "waiting": ("screening", "completed", 82, True, False),
        "rejected": ("rejected", "completed", 0, False, False),
        "held": ("holded", "completed", 75, False, False),
        "timed_out": ("screening", "completed", None, False, False),
        "working": ("screening", "in_progress", None, None, False),
    }
    with database.begin() as c:
        c.execute(text("SET session_replication_role = replica"))  # only the tables under test
        c.execute(
            text(
                "INSERT INTO group_pipeline_stages (stage_id, group_id, organization_id, stage_type, "
                "stage_order, state, created_at, updated_at) VALUES "
                "(:s1, :group, :org, 'assessment', 1, 'active', now(), now()), "
                "(:s2, :group, :org, 'ai_interview', 2, 'not_started', now(), now())"
            ),
            ids,
        )
        apps = {}
        for name, (app_status, status, score, passed, moved) in people.items():
            apps[name] = str(uuid.uuid4())
            row = {**ids, "app": apps[name], "person": str(uuid.uuid4()), "app_status": app_status,
                   "status": status, "score": score, "passed": passed}
            c.execute(
                text(
                    "INSERT INTO candidate_applications (application_id, candidate_id, position_id, group_id, "
                    "organization_id, status, applied_at, is_deleted) "
                    "VALUES (:app, :person, :position, :group, :org, :app_status, now(), false)"
                ),
                row,
            )
            insert = text(
                "INSERT INTO candidate_pipeline_progress (progress_id, application_id, stage_id, status, score, passed) "
                "VALUES (gen_random_uuid(), :app, :stage, :status, :score, :passed)"
            )
            c.execute(insert, {**row, "stage": ids["s1"]})
            if moved:
                c.execute(insert, {**row, "stage": ids["s2"], "status": "unlocked", "score": None, "passed": None})

    command.upgrade(config, "0003_candidate_results")

    with database.connect() as c:
        rows = c.execute(
            text(
                "SELECT application_id, grading_status, ai_score, score, passed, decision, result_origin, "
                "decision_by FROM candidate_pipeline_progress WHERE stage_id = :s1"
            ),
            ids,
        ).mappings()
        found = {str(r["application_id"]): r for r in rows}
    got = {n: (found[a]["grading_status"], found[a]["decision"], found[a]["result_origin"]) for n, a in apps.items()}
    assert got == {
        "moved": ("graded", "advanced", "unknown"),
        "waiting": ("graded", "undecided", "unknown"),
        "rejected": ("graded", "rejected", "unknown"),
        "held": ("graded", "held", "unknown"),
        "timed_out": ("not_completed", "undecided", "unknown"),
        "working": ("in_progress", "undecided", None),
    }
    for name, (_, _, score, passed, _) in people.items():
        row = found[apps[name]]
        assert (row["score"], row["ai_score"], row["passed"]) == (score, score, passed)
        assert row["decision_by"] is None
