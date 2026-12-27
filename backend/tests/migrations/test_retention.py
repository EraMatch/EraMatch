"""retention against a real database: old captured data goes, recent data and scores stay"""

import asyncio
from datetime import datetime, timedelta
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool
from sqlmodel.ext.asyncio.session import AsyncSession

from app.core.config import settings
from app.db import migrations
from app.models import InterviewResponse, OngoingAssessment, OngoingInterview, RetentionPolicy
from app.services.consent import run_retention

from test_migrations import database  # noqa: F401  (fixture, skips without a server)


def test_only_expired_data_of_enabled_organizations_is_removed(database, tmp_path, monkeypatch):  # noqa: F811
    migrations.upgrade()
    monkeypatch.chdir(tmp_path)
    (tmp_path / "static").mkdir()
    org, other = uuid4(), uuid4()
    now = datetime.utcnow()

    def media(name):
        (tmp_path / "static" / name).write_bytes(b"x")
        return f"/static/{name}"

    def interview(owner, age):
        session_id = uuid4()
        return [
            OngoingInterview(
                session_id=session_id, config_id=uuid4(), application_id=uuid4(), organization_id=owner,
                interview_type="recorded", started_at=now - timedelta(days=age),
            ),
            InterviewResponse(
                session_id=session_id, question_id="q1", question_order=1, question_text="why",
                video_url=media(f"{session_id}.webm"), transcript="words",
            ),
        ]

    old, recent, foreign = interview(org, 40), interview(org, 1), interview(other, 40)
    assessment = OngoingAssessment(
        assessment_id=uuid4(), application_id=uuid4(), organization_id=org, assigned_questions={},
        started_at=now - timedelta(days=40), recording_url=media("screen.webm"), total_points=7,
    )

    async def run(dry_run):
        engine = create_async_engine(settings.DATABASE_URL, poolclass=NullPool)
        try:
            async with AsyncSession(engine, expire_on_commit=False) as session:
                return await run_retention(session, dry_run=dry_run)
        finally:
            await engine.dispose()

    async def seed():
        engine = create_async_engine(settings.DATABASE_URL, poolclass=NullPool)
        async with AsyncSession(engine, expire_on_commit=False) as session:
            await session.execute(text("SET session_replication_role = replica"))  # no parent rows needed
            session.add_all([*old, *recent, *foreign, assessment,
                             RetentionPolicy(organization_id=org, days=30, enabled=True),
                             RetentionPolicy(organization_id=other, days=30, enabled=False)])
            await session.commit()
        await engine.dispose()

    asyncio.run(seed())
    files = lambda: len(list((tmp_path / "static").iterdir()))

    [report] = asyncio.run(run(dry_run=True))
    assert (report["rows"], report["files"], files()) == (2, 2, 4)

    [report] = asyncio.run(run(dry_run=False))
    assert (report["rows"], report["failed_files"], files()) == (2, 0, 2)
    with database.connect() as db:
        assert db.execute(text("select count(*) from interview_responses")).scalar() == 2
        assert db.execute(text("select recording_url, total_points from ongoing_assessments")).one() == (None, 7)
