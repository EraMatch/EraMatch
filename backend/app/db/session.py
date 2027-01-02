"""
Database session configuration for PostgreSQL.
"""

from collections.abc import AsyncGenerator

from sqlmodel import create_engine, Session
from sqlmodel.ext.asyncio.session import AsyncSession
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from sqlalchemy.orm import sessionmaker

from app.core.config import settings

# Create async engine
# Note: statement_cache_size=0 is required for Supabase's pgbouncer (transaction mode)
engine = create_async_engine(
    settings.DATABASE_URL,
    echo=False,  # Set to False to disable query logging and improve performance
    future=True,
    pool_size=5,
    max_overflow=10,
    pool_timeout=30,
    # Discard stale connections before handing them to the app.
    # Prevents ConnectionDoesNotExistError when pgbouncer drops idle connections.
    pool_pre_ping=True,
    # Recycle connections after 4 minutes — before Supabase's idle timeout fires.
    pool_recycle=240,
    connect_args={
        "statement_cache_size": 0,  # Required for pgbouncer transaction mode
        "prepared_statement_cache_size": 0,
    },
)

# Session factory
async_session_factory = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)

# --- Synchronous Support (psycopg2) ---
# Used primarily in background workers (Celery) for stability on Windows
sync_url = settings.DATABASE_URL.replace("postgresql+asyncpg://", "postgresql://")
sync_engine = create_engine(
    sync_url,
    echo=False,
    pool_size=5,
    max_overflow=10,
    pool_pre_ping=True,
    pool_recycle=240,
    connect_args={
        "options": "-c statement_timeout=30000" # Optional: 30s timeout
    }
)

sync_session_factory = sessionmaker(
    sync_engine,
    class_=Session,
    expire_on_commit=False,
)


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    """Dependency to get database session."""
    async with async_session_factory() as session:
        try:
            yield session
        finally:
            await session.close()


async def init_db() -> None:
    """Refuse to start when the database does not match this version of the code."""
    from app.db.migrations import ensure_up_to_date

    async with engine.connect() as conn:
        await conn.run_sync(ensure_up_to_date)
