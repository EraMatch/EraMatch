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
