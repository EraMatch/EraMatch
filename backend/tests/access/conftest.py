"""
Role and two-organization tests against a real, throwaway PostgreSQL database.

Set MIGRATION_TEST_SERVER, for example postgresql://test:test@localhost:5432
"""
import os
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool
from sqlmodel import Session, SQLModel
from sqlmodel.ext.asyncio.session import AsyncSession

SERVER = os.getenv("MIGRATION_TEST_SERVER")
if not SERVER:
    collect_ignore_glob = ["test_*.py"]
else:
    from app.api import deps
    from app.main import app


@pytest.fixture(scope="session")
def database():
    name = f"em_{uuid.uuid4().hex[:10]}"
    admin = create_engine(f"{SERVER}/postgres", isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f"CREATE DATABASE {name}"))
    engine = create_engine(f"{SERVER}/{name}")
    SQLModel.metadata.create_all(engine)
    yield engine, f"{SERVER}/{name}".replace("postgresql://", "postgresql+asyncpg://")
    engine.dispose()
    with admin.connect() as connection:
        connection.execute(text(f"DROP DATABASE {name} WITH (FORCE)"))
    admin.dispose()


@pytest.fixture
def client(database):
    engine = create_async_engine(database[1], poolclass=NullPool)

    async def test_db():
        async with AsyncSession(engine, expire_on_commit=False) as session:
            yield session

    app.dependency_overrides[deps.get_db] = test_db
    with_client = TestClient(app, raise_server_exceptions=False)
    yield with_client
    app.dependency_overrides.clear()


@pytest.fixture
def db(database):
    with Session(database[0], expire_on_commit=False) as session:
        yield session


@pytest.fixture
def two_orgs(db):
    from world import make_org

    return make_org(db), make_org(db)
