"""
Database migrations.

Run before starting a new version of the app:

    python -m app.db.migrations upgrade          # new or already versioned database
    python -m app.db.migrations upgrade --adopt  # existing database without versions
    python -m app.db.migrations check            # exit 1 when the database is behind
"""
import argparse
import sys
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Connection, create_engine, inspect, pool, text

from app.core.config import settings

BACKEND_DIR = Path(__file__).resolve().parents[2]
BASELINE = "0001"
# Any fixed number works, as long as every deploy uses the same one.
LOCK_ID = 7204172


class MigrationError(RuntimeError):
    pass


def sync_database_url() -> str:
    return settings.DATABASE_URL.replace("postgresql+asyncpg://", "postgresql+psycopg2://")


def alembic_config() -> Config:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    return config


def head_revision() -> str:
    return ScriptDirectory.from_config(alembic_config()).get_current_head()


def current_revision(connection: Connection) -> str | None:
    return MigrationContext.configure(connection).get_current_revision()


def ensure_up_to_date(connection: Connection) -> None:
    """Raise when the database schema does not match this version of the code."""
    current, head = current_revision(connection), head_revision()
    if current != head:
        raise MigrationError(
            f"Database is at revision {current or 'none'}, this code needs {head}. "
            "Run: python -m app.db.migrations upgrade"
        )


def upgrade(adopt: bool = False) -> None:
    engine = create_engine(sync_database_url(), poolclass=pool.NullPool)
    with engine.connect() as lock, engine.connect() as connection:
        # Held on its own connection, so a second deploy waits here.
        lock.execute(text("SELECT pg_advisory_lock(:id)"), {"id": LOCK_ID})
        try:
            config = alembic_config()
            config.attributes["connection"] = connection
            has_tables = inspect(connection).has_table("organizations")
            versioned = current_revision(connection) is not None
            connection.rollback()
            if has_tables and not versioned:
                if not adopt:
                    raise MigrationError(
                        "This database has tables but no version. Back it up, "
                        "then run again with --adopt."
                    )
                command.stamp(config, BASELINE)
                connection.commit()
            command.upgrade(config, "head")
            connection.commit()
        finally:
            lock.execute(text("SELECT pg_advisory_unlock(:id)"), {"id": LOCK_ID})


def main() -> int:
    parser = argparse.ArgumentParser(description="EraMatch database migrations")
    parser.add_argument("action", choices=["upgrade", "check"])
    parser.add_argument("--adopt", action="store_true", help="version an existing database")
    args = parser.parse_args()
    try:
        if args.action == "upgrade":
            upgrade(adopt=args.adopt)
        else:
            engine = create_engine(sync_database_url(), poolclass=pool.NullPool)
            with engine.connect() as connection:
                ensure_up_to_date(connection)
    except MigrationError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print("Database is up to date.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
