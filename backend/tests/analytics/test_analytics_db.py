"""Analytics against a real postgres, with hand worked expected numbers.

Needs ANALYTICS_TEST_DB, a database already at the current schema, for example
postgresql://test@127.0.0.1:55432/em_analytics. Everything is rolled back.
"""
import os
from datetime import datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlmodel.ext.asyncio.session import AsyncSession

from app import models as m
from app.core.exceptions import ForbiddenException, NotFoundException
from app.services.admin import AdminService
from app.services.analytics import AnalyticsService
from app.services.recruiter import RecruiterService

URL = os.getenv("ANALYTICS_TEST_DB")
if not URL:
    pytest.skip("ANALYTICS_TEST_DB is not set", allow_module_level=True)

NOW = datetime(2026, 6, 30, 12)

# owned by the results stream, created here only so this module runs on its own
CONTRACT = [
    "ALTER TABLE candidate_pipeline_progress "
    "ADD COLUMN IF NOT EXISTS grading_status varchar(20) NOT NULL DEFAULT 'not_started', "
    "ADD COLUMN IF NOT EXISTS ai_score numeric, ADD COLUMN IF NOT EXISTS human_score numeric, "
    "ADD COLUMN IF NOT EXISTS pass_mark numeric, ADD COLUMN IF NOT EXISTS grading_meta jsonb, "
    "ADD COLUMN IF NOT EXISTS decision varchar(20) NOT NULL DEFAULT 'undecided', "
    "ADD COLUMN IF NOT EXISTS decision_at timestamp, ADD COLUMN IF NOT EXISTS decision_sent_at timestamp",
    "CREATE TABLE IF NOT EXISTS application_events (id uuid PRIMARY KEY DEFAULT gen_random_uuid(), "
    "organization_id uuid NOT NULL, application_id uuid NOT NULL, stage_id uuid, type varchar(40) NOT NULL, "
    "from_value text, to_value text, reason text, actor_id uuid, actor_type varchar(10) NOT NULL, "
    "created_at timestamp NOT NULL DEFAULT now())",
]


def days_ago(n):
    return NOW - timedelta(days=n)


@pytest_asyncio.fixture
async def session():
    engine = create_async_engine(URL.replace("postgresql://", "postgresql+asyncpg://"))
    async with engine.connect() as connection:
        transaction = await connection.begin()
        for statement in CONTRACT:
            await connection.execute(text(statement))
        async with AsyncSession(bind=connection, expire_on_commit=False) as session:
            yield session
        await transaction.rollback()
    await engine.dispose()


async def add(session, *rows):
    for row in rows:
        session.add(row)
        await session.flush()
    return rows[-1]


async def make_org(session):
    org = await add(session, m.Organization(
        id=uuid4(), organization_name="org", admin_email=f"{uuid4()}@x.test", admin_password_hash="x"))
    users = {}
    for key, role in (("admin", "Admin"), ("hr", "HR"), ("other_hr", "HR")):
        users[key] = await add(session, m.OrganizationUser(
            id=uuid4(), organization_id=org.id, email=f"{uuid4()}@x.test", password_hash="x",
            first_name=key, last_name="user", role=role))
    project = await add(session, m.Project(id=uuid4(), organization_id=org.id, name="p"))
    position = await add(session, m.Position(
        id=uuid4(), project_id=project.id, organization_id=org.id, job_title="Backend",
        assigned_hr_id=users["hr"].id, created_at=days_ago(60)))
    group = await add(session, m.CandidateGroup(
        id=uuid4(), position_id=position.id, organization_id=org.id, group_name="g"))
    stage = await add(session, m.GroupStageConfig(
        stage_id=uuid4(), group_id=group.id, organization_id=org.id, stage_type="assessment", stage_order=1))
    return SimpleNamespace(org=org, users=users, position=position, group=group, stage=stage)


def viewer(org, key, role):
    return SimpleNamespace(id=org.users[key].id, organization_id=org.org.id, role=role)


async def candidate(session, org, name, applied, source="cv_upload", progress=None):
    profile = await add(session, m.CandidateProfile(
        id=uuid4(), organization_id=org.org.id, email=f"{uuid4()}@x.test", full_name=name))
    app = await add(session, m.CandidateApplication(
        id=uuid4(), candidate_id=profile.id, position_id=org.position.id, organization_id=org.org.id,
        group_id=org.group.id if progress is not None else None, source=source, applied_at=applied))
    if progress is not None:
        row = await add(session, m.CandidateStageProgress(
            progress_id=uuid4(), application_id=app.id, stage_id=org.stage.stage_id,
            unlocked_at=progress.pop("unlocked_at"), completed_at=progress.pop("completed_at", None)))
        if progress:
            sets = ", ".join(f"{k} = :{k}" for k in progress)
            await session.execute(
                text(f"UPDATE candidate_pipeline_progress SET {sets} WHERE progress_id = :id"),
                {**progress, "id": row.progress_id})
    return app


async def seed(session):
    """Seven applications.

    five finished the assessment after 1, 2, 3, 4 and 10 days, opened 30 days ago:
      ann  ai 80, advanced 2 days after finishing, sent
      ben  ai 40, human 60, advanced 2 days after, not sent
      cat  ai 45, rejected 2 days after, sent
      dan  needs review
      eve  grading failed
    fay opened the assessment 9 days ago and has not finished
    gus applied but is in no group
    """
    org = await make_org(session)
    opened = days_ago(30)

    def done(after, **values):
        finished = opened + timedelta(days=after)
        if "decision" in values:
            values["decision_at"] = finished + timedelta(days=2)
        return {"unlocked_at": opened, "completed_at": finished, "pass_mark": 50, **values}

    await candidate(session, org, "ann", days_ago(40), progress=done(1, grading_status="graded", ai_score=80, decision="advanced", decision_sent_at=days_ago(20)))
    await candidate(session, org, "ben", days_ago(40), progress=done(2, grading_status="graded", ai_score=40, human_score=60, decision="advanced"))
    await candidate(session, org, "cat", days_ago(40), progress=done(3, grading_status="graded", ai_score=45, decision="rejected", decision_sent_at=days_ago(20)))
    await candidate(session, org, "dan", days_ago(40), progress=done(4, grading_status="needs_review"))
    await candidate(session, org, "eve", days_ago(40), progress=done(10, grading_status="grading_failed"))
    await candidate(session, org, "fay", days_ago(40), progress={"unlocked_at": days_ago(9)})
    await candidate(session, org, "gus", days_ago(40), source="google_drive")
    return org


def by_key(result):
    return {i["key"]: i for s in result["sections"] for i in s["metrics"] + s.get("extra", [])}


async def view(session, org, name, key="admin", role="admin", **filters):
    return await AnalyticsService(session, viewer(org, key, role), now=NOW).view(name, **filters)


@pytest.mark.asyncio
async def test_today(session):
    org = await seed(session)
    numbers = by_key(await view(session, org, "today", "hr", "hr"))

    assert {k: v["value"] for k, v in numbers.items()} == {
        "needs_review": 1, "grading_failed": 1, "ready": 0, "unfinished": 0,
        "unsent": 1, "held": 0, "stuck": 1, "flags": 0,
    }


@pytest.mark.asyncio
async def test_position_funnel_time_and_scores(session):
    org = await seed(session)
    result = await view(session, org, "position", position_id=org.position.id)
    numbers = by_key(result)

    funnel = next(s for s in result["sections"] if s["key"] == "funnel")
    assert [i["value"] for i in funnel["metrics"]] == [7, 6, 6, 2, 0, 0]
    # days 1, 2, 3, 4, 10
    assert numbers["finish:assessment"]["value"] == 3.0
    assert numbers["finish90:assessment"]["value"] == 10.0
    assert numbers["finish:assessment"]["n"] == 5
    # only three decisions
    assert numbers["decide:assessment"]["value"] is None
    assert numbers["decide:assessment"]["note"] == "too few to compare (n=3)"
    # effective scores 80, 60, 45 against pass mark 50
    assert [numbers[f"score:assessment:{i}"]["value"] for i in range(10)] == [0, 0, 0, 0, 1, 0, 1, 0, 1, 0]
    assert numbers["below:assessment"]["value"] == 1
    assert numbers["noscore:assessment"]["value"] == 2
    assert next(s for s in result["sections"] if s["kind"] == "histogram")["pass_mark"] == 50


@pytest.mark.asyncio
async def test_ai_quality(session):
    org = await seed(session)
    numbers = by_key(await view(session, org, "ai-quality"))

    assert (numbers["failure_rate"]["value"], numbers["failure_rate"]["n"]) == (20.0, 5)
    assert numbers["override_rate"]["value"] is None  # three ai scores
    assert numbers["override_rate"]["note"] == "too few to compare (n=3)"
    assert numbers["language:not recorded"]["n"] == 4


@pytest.mark.asyncio
async def test_admin_sources_time_to_hire_and_risk(session):
    org = await seed(session)
    result = await view(session, org, "admin")
    numbers = by_key(result)

    assert numbers["source:cv_upload"]["value"] == 6
    assert numbers["source_hired:cv_upload"]["value"] == 0.0
    assert numbers["source_hired:google_drive"]["value"] is None
    assert numbers["time_to_hire"]["value"] is None
    assert numbers["time_to_hire"]["note"].startswith("no data yet")
    risk = numbers[f"risk:{org.position.id}"]
    assert risk["note"] == "no new application in 14 days; 2 waiting over 7 days for a decision"
    assert numbers[f"load_waiting:{org.users['hr'].id}"]["value"] == 2


@pytest.mark.asyncio
async def test_people_behind_a_number_with_their_last_change(session):
    org = await seed(session)
    service = AnalyticsService(session, viewer(org, "hr", "hr"), now=NOW)
    stuck = await service.people("today", "stuck")
    assert [p["name"] for p in stuck["people"]] == ["fay"]
    assert stuck["people"][0]["last_change"] is None

    await session.execute(
        text("INSERT INTO application_events (organization_id, application_id, type, actor_type, created_at) "
             "VALUES (:o, :a, 'stage_opened', 'system', :t)"),
        {"o": org.org.id, "a": stuck["people"][0]["application_id"], "t": days_ago(9)})
    stuck = await service.people("today", "stuck")
    assert stuck["people"][0]["last_change"]["by"] == "system"


@pytest.mark.asyncio
async def test_another_organization_sees_nothing(session):
    org = await seed(session)
    other = await make_org(session)

    assert all(i["value"] == 0 for i in by_key(await view(session, other, "today")).values())
    quality = by_key(await view(session, other, "ai-quality"))
    assert quality["failure_rate"]["n"] == 0
    with pytest.raises(NotFoundException):
        await view(session, other, "position", position_id=org.position.id)


@pytest.mark.asyncio
async def test_recruiters_only_see_their_positions(session):
    org = await seed(session)
    result = await view(session, org, "today", "other_hr", "hr")

    assert result["empty_reason"] == "no data yet: no positions are assigned to you"
    assert all(i["value"] == 0 for i in by_key(result).values())
    with pytest.raises(NotFoundException):
        await view(session, org, "position", "other_hr", "hr", position_id=org.position.id)
    with pytest.raises(ForbiddenException):
        await view(session, org, "admin", "hr", "hr")


@pytest.mark.asyncio
async def test_empty_range_says_why(session):
    org = await seed(session)
    result = await view(session, org, "position", position_id=org.position.id,
                        date_from=NOW.date(), date_to=NOW.date())
    assert result["empty_reason"] == "no data yet: no applications between 2026-06-30 and 2026-06-30"


@pytest.mark.asyncio
async def test_a_failing_query_is_an_error_not_a_zero(session):
    org = await seed(session)
    await session.execute(text("DROP TABLE application_events"))
    with pytest.raises(Exception, match="application_events"):
        await AnalyticsService(session, viewer(org, "hr", "hr"), now=NOW).people("today", "stuck")


# the older dashboard endpoints: missing data is none, and nothing is inferred

@pytest.mark.asyncio
async def test_admin_funnel_counts_each_step_from_its_own_records(session):
    org = await seed(session)
    result = await AdminService(session, viewer(org, "admin", "admin")).get_pipeline_stats()
    assert [(s.stage, s.count) for s in result.stages] == [
        ("Applied", 7), ("In a group", 6), ("Assessment", 6), ("Interview", 0), ("Offer", 0)]


@pytest.mark.asyncio
async def test_no_hires_means_no_time_to_fill(session):
    org = await seed(session)
    admin = AdminService(session, viewer(org, "admin", "admin"))
    assert (await admin.get_global_stats()).avgTimeToFill is None


@pytest.mark.asyncio
async def test_group_without_scores_has_no_scores(session):
    org = await seed(session)
    service = RecruiterService(session, viewer(org, "hr", "hr"))
    stats = await service.get_group_technical_ai(org.group.id)
    assert (stats.tech.avgScore, stats.tech.passRate, stats.ai.avgScore) == (None, None, None)
    analysis = await service.get_group_analysis(org.group.id)
    assert (analysis.cvMatch, analysis.flaggedCandidates, analysis.totalCandidates) == (None, 0, 6)


@pytest.mark.asyncio
async def test_position_insights_without_scores(session):
    org = await seed(session)
    result = await RecruiterService(session, viewer(org, "hr", "hr")).get_position_insights(org.position.id)
    assert (result.scores.assessment, result.scores.interview, result.qualityScore) == (None, None, None)
    assert result.conversion == 85.7  # 6 of 7 are in a group


@pytest.mark.asyncio
@pytest.mark.parametrize("call", [
    lambda a, r, g: a.get_global_stats(),
    lambda a, r, g: a.get_pipeline_stats(),
    lambda a, r, g: r.get_group_risks(g),
    lambda a, r, g: r.get_group_technical_ai(g),
])
async def test_old_endpoints_do_not_turn_a_failure_into_zeros(session, call):
    org = await seed(session)
    await session.execute(text("ALTER TABLE candidate_applications RENAME TO gone"))
    admin = AdminService(session, viewer(org, "admin", "admin"))
    recruiter = RecruiterService(session, viewer(org, "hr", "hr"))
    with pytest.raises(Exception, match="candidate_applications"):
        await call(admin, recruiter, org.group.id)


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["get_position_insights", "get_position_groups"])
async def test_position_views_stay_inside_the_organization(session, name):
    org = await seed(session)
    other = await make_org(session)
    service = RecruiterService(session, viewer(other, "hr", "hr"))
    with pytest.raises(NotFoundException):
        await getattr(service, name)(org.position.id)
