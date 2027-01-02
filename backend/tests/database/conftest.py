"""
Service tests against a real PostgreSQL server.

Set MIGRATION_TEST_SERVER, for example postgresql://test:test@localhost:5432
The run creates one migrated database and drops it at the end. Every test makes its own organization.
"""
import os
import uuid
from contextlib import asynccontextmanager
from types import SimpleNamespace

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import create_engine, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

SERVER = os.getenv("MIGRATION_TEST_SERVER")
if SERVER:
    # tests never put work in a real queue
    os.environ["CELERY_BROKER_URL"] = "memory://"
    os.environ["CELERY_RESULT_BACKEND"] = "cache+memory://"


def pytest_ignore_collect(collection_path, config):
    return True if not SERVER and collection_path.name.startswith("test_") else None


@pytest.fixture(scope="session")
def database_url():
    from app.core.config import settings
    from app.db import migrations

    name = f"em_{uuid.uuid4().hex[:10]}"
    admin = create_engine(f"{SERVER}/postgres", isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f"CREATE DATABASE {name}"))
    patch = pytest.MonkeyPatch()
    url = f"{SERVER}/{name}".replace("postgresql://", "postgresql+asyncpg://")
    patch.setattr(settings, "DATABASE_URL", url)
    try:
        migrations.upgrade()
        yield url
    finally:
        patch.undo()
        with admin.connect() as connection:
            connection.execute(text(f"DROP DATABASE {name} WITH (FORCE)"))
        admin.dispose()


@pytest_asyncio.fixture
async def sessions(database_url, monkeypatch):
    """Session factory, also used by the code that opens its own sessions."""
    from app.api.v1 import candidate_assessment
    from app.core.config import settings
    from app.db import session as db_session
    from app.services.live_interview import judge

    engine = create_async_engine(database_url, poolclass=NullPool)
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def get_session():
        async with factory() as session:
            yield session

    monkeypatch.setattr(settings, "AI_SERVICE_KEY", uuid.uuid4().hex * 2)
    monkeypatch.setattr(db_session, "async_session_factory", factory)
    monkeypatch.setattr(candidate_assessment, "async_session_factory", factory)
    monkeypatch.setattr(judge, "get_session", get_session)
    yield factory
    await engine.dispose()


@pytest_asyncio.fixture
async def db(sessions):
    async with sessions() as session:
        yield session


@pytest.fixture
def outbox(monkeypatch, sessions):
    """No test sends a real email."""
    from app.services import results
    from app.services.email import EmailService

    sent = []

    async def send_email_async(subject, to, body, *args, **kwargs):
        sent.append((to, subject))
        return "sent"

    async def send_named(*args, **kwargs):
        sent.append((kwargs.get("email") or args[0], kwargs.get("subject", "rejection")))

    monkeypatch.setattr(results, "async_session_factory", sessions)
    monkeypatch.setattr(EmailService, "send_email_async", staticmethod(send_email_async))
    monkeypatch.setattr(EmailService, "send_custom_offer_email", staticmethod(send_named))
    monkeypatch.setattr(EmailService, "send_rejection_email", staticmethod(send_named))
    return sent


class World:
    """One organization with a group of three stages: assessment (running), ai interview, live interview."""

    def __init__(self, session):
        self.db = session

    async def build(self):
        from app.models import (
            Assessment,
            CandidateGroup,
            GroupStageConfig,
            Organization,
            OrganizationUser,
            Position,
            Project,
        )

        tag = uuid.uuid4().hex[:8]
        self.org = Organization(organization_name=tag, admin_email=f"{tag}@example.com", admin_password_hash="x")
        await self.add(self.org)

        async def user(role):
            row = OrganizationUser(
                organization_id=self.org.id,
                email=f"{role}-{uuid.uuid4().hex[:8]}@example.com",
                password_hash="x",
                first_name=role.title(),
                last_name="User",
                role=role,
            )
            await self.add(row)
            return row

        self.hr, self.other_hr = await user("hr"), await user("hr")
        self.tech = await user("technical")
        # like AuthService: the admin signs in as the organization, there is no user row
        self.admin = OrganizationUser(
            id=self.org.id, organization_id=self.org.id, email=self.org.admin_email, password_hash="x",
            first_name=tag, last_name="", role="admin", status="active",
        )
        project = Project(organization_id=self.org.id, name="project")
        await self.add(project)
        self.position = Position(
            project_id=project.id, organization_id=self.org.id, job_title="Engineer", assigned_hr_id=self.hr.id
        )
        await self.add(self.position)
        self.group = CandidateGroup(position_id=self.position.id, organization_id=self.org.id, group_name="group")
        await self.add(self.group)
        self.assessment = Assessment(organization_id=self.org.id, title="assessment", passing_score=70)
        await self.add(self.assessment)
        self.stages = {}
        for order, kind in enumerate(("assessment", "ai_interview", "live_interview"), start=1):
            stage = GroupStageConfig(
                group_id=self.group.id,
                organization_id=self.org.id,
                stage_type=kind,
                stage_order=order,
                state="active" if order == 1 else "not_started",
                config_id=self.assessment.id if order == 1 else None,
            )
            await self.add(stage)
            self.stages[kind] = stage
        await self.db.commit()
        return self

    async def add(self, row):
        self.db.add(row)
        await self.db.flush()
        return row

    async def person(self, score=None, stage="assessment", name=None):
        """A candidate in a stage: with a score graded by the ai, else only invited."""
        from app.models import CandidateApplication, CandidateProfile, CandidateStageProgress

        name = name or f"person {uuid.uuid4().hex[:6]}"
        profile = await self.add(
            CandidateProfile(
                organization_id=self.org.id, email=f"{uuid.uuid4().hex[:10]}@example.com", full_name=name
            )
        )
        app = await self.add(
            CandidateApplication(
                candidate_id=profile.id,
                position_id=self.position.id,
                organization_id=self.org.id,
                group_id=self.group.id,
                status="screening",
            )
        )
        await self.add(
            CandidateStageProgress(application_id=app.id, stage_id=self.stages[stage].stage_id, status="unlocked")
        )
        if score is not None:
            await self.grade(app, score, stage)
        await self.db.commit()
        return SimpleNamespace(app=app, profile=profile, id=app.id)

    async def grade(self, app, score, stage="assessment"):
        from app.services import results

        await results.mark_started(self.db, app.id, self.stages[stage].stage_id)
        await results.record_grading(self.db, app.id, self.stages[stage].stage_id, "graded", score)

    async def fail(self, person, stage="assessment", status="grading_failed"):
        from app.services import results

        await results.record_grading(self.db, person.id, self.stages[stage].stage_id, status, error="service down")
        await self.db.commit()

    async def progress(self, person, stage="assessment"):
        from app.models import CandidateStageProgress

        res = await self.db.execute(
            select(CandidateStageProgress)
            .where(
                CandidateStageProgress.application_id == person.id,
                CandidateStageProgress.stage_id == self.stages[stage].stage_id,
            )
            .execution_options(populate_existing=True)
        )
        return res.scalars().first()

    async def status(self, person):
        await self.db.refresh(person.app)
        return person.app.status

    async def set_state(self, stage, state):
        self.stages[stage].state = state
        await self.db.commit()

    async def events(self, person, type=None):
        from app.models import ApplicationEvent

        query = select(ApplicationEvent).where(ApplicationEvent.application_id == person.id)
        if type:
            query = query.where(ApplicationEvent.type == type)
        return list((await self.db.execute(query.order_by(ApplicationEvent.created_at))).scalars().all())

    def service(self, user=None):
        from app.services.group import GroupService

        return GroupService(self.db, user or self.hr)


@pytest_asyncio.fixture
async def world(db, outbox):
    return await World(db).build()


@pytest_asyncio.fixture
async def api(sessions, world):
    """HTTP client factory. Each caller is a recruiter or a candidate of the test world."""
    from app.api import deps
    from app.main import app

    async def get_db():
        async with sessions() as session:
            yield session

    @asynccontextmanager
    async def as_(user=None, candidate=None):
        app.dependency_overrides[deps.get_db] = get_db
        app.dependency_overrides[deps.get_token] = lambda: "test"
        if user is not None:
            app.dependency_overrides[deps.get_current_user] = lambda: user
        if candidate is not None:
            app.dependency_overrides[deps.get_current_candidate] = lambda: candidate
        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test/api/v1"
            ) as client:
                yield client
        finally:
            app.dependency_overrides.clear()

    return as_
