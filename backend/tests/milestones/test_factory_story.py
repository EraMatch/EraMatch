"""
The story data set in a freshly migrated database: what the api says is what expected.json says.
"""
import json
import uuid
from collections import Counter

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.utils.factory import __main__ as factory
from app.utils.factory.generate import password
from tests.milestones.conftest import postgres_server, client_for, sign_in

pytestmark = pytest.mark.asyncio


@pytest.fixture(scope="module")
def story(tmp_path_factory):
    """(database url, expected records by progress id)."""
    from app.core.config import settings
    from app.db import migrations

    server, name = postgres_server(), f"em_qa_{uuid.uuid4().hex[:10]}"
    admin = create_engine(f"{server}/postgres", isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f"CREATE DATABASE {name}"))
    url = f"{server}/{name}".replace("postgresql://", "postgresql+asyncpg://")
    out = tmp_path_factory.mktemp("factory")
    try:
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(settings, "DATABASE_URL", url)
            patch.setenv("DATABASE_URL", url)
            migrations.upgrade()
            assert factory.main(["build", "--seed", "7", "--profile", "story", "--check", "--today", "--out", str(out)]) == 0
        expected = json.loads((out / "expected.json").read_text())
        yield url, {r["progress_id"]: r for r in expected}
    finally:
        with admin.connect() as connection:
            connection.execute(text(f"DROP DATABASE {name} WITH (FORCE)"))
        admin.dispose()


async def test_every_screen_agrees_with_the_expected_numbers(story):
    url, expected = story
    engine = create_async_engine(url, poolclass=NullPool)
    sessions = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with sessions() as db:
        async def rows(sql):
            return (await db.execute(text(sql))).mappings().all()

        orgs = await rows("SELECT organization_id, admin_email FROM organizations")
        groups = await rows("SELECT group_id, organization_id FROM candidate_groups")
        stages = await rows("SELECT group_id, stage_type FROM group_pipeline_stages ORDER BY group_id, stage_order")
        progress = {
            (str(r["application_id"]), r["stage_type"]): str(r["progress_id"])
            for r in await rows(
                "SELECT p.progress_id, p.application_id, s.stage_type FROM candidate_pipeline_progress p "
                "JOIN group_pipeline_stages s ON s.stage_id = p.stage_id"
            )
        }
        applications = Counter(
            r["organization_id"] for r in await rows("SELECT organization_id FROM candidate_applications")
        )

    checked, wrong = set(), []
    async with client_for(sessions) as client:
        for org in orgs:
            headers = await sign_in(client, "/auth/admin/login", email=org["admin_email"], password=password())

            async def get(path):
                response = await client.get(path, headers=headers)
                assert response.status_code == 200, f"{path}: {response.text[:300]}"
                return response.json()

            own = [g["group_id"] for g in groups if g["organization_id"] == org["organization_id"]]
            for group_id in own:
                matrix = {
                    r["application_id"]: r
                    for r in (await get(f"/recruiter/groups/{group_id}/candidates/progress"))["candidates"]
                }
                for stage in (s["stage_type"] for s in stages if s["group_id"] == group_id):
                    for item in (await get(f"/recruiter/groups/{group_id}/results?stage={stage}"))["items"]:
                        key = progress[item["application_id"], stage]
                        want = expected[key]
                        checked.add(key)
                        got = {k: item[k] for k in ("ai_score", "pass_mark")}
                        need = {k: want[k] for k in ("ai_score", "pass_mark")}
                        if want["grading_status"]:
                            got["grading_status"], need["grading_status"] = item["grading_status"], want["grading_status"]
                        if item["human_score"] is None:
                            got["verdict"], need["verdict"] = item["verdict"], want["verdict"]
                        row = matrix[item["application_id"]][stage]
                        got["matrix"], need["matrix"] = row["score"], item["effective_score"]
                        if got != need:
                            wrong.append((stage, item["name"], got, need))
            dashboard = await get("/recruiter/analytics")
            assert dashboard["overview"]["totalCandidates"] == applications[org["organization_id"]]
            assert dashboard["overview"]["totalGroups"] == len(own)
            await get("/analytics/today")
            await get("/analytics/admin")
            await get("/analytics/ai-quality")
    await engine.dispose()
    assert not wrong, wrong[:5]
    assert checked == set(expected)
