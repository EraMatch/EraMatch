"""
Tokens and pending actions through the real app and a throwaway PostgreSQL database.

Set MIGRATION_TEST_SERVER, for example postgresql://test:test@localhost:5432
"""
import os
import uuid
from datetime import datetime, timedelta

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine, text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool
from sqlmodel import SQLModel, select
from sqlmodel.ext.asyncio.session import AsyncSession

SERVER = os.getenv("MIGRATION_TEST_SERVER")
if not SERVER:
    pytest.skip("MIGRATION_TEST_SERVER is not set", allow_module_level=True)

from app import models as m  # noqa: E402
from app.api.deps import get_db  # noqa: E402
from app.core.security import create_access_token  # noqa: E402
from app.main import app  # noqa: E402

API = "/api/v1/recruiter"


@pytest.fixture(scope="module")
def database_url():
    name = f"em_{uuid.uuid4().hex[:10]}"
    admin = create_engine(f"{SERVER}/postgres", isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f"CREATE DATABASE {name}"))
    engine = create_engine(f"{SERVER}/{name}")
    SQLModel.metadata.create_all(engine)
    engine.dispose()
    yield f"{SERVER}/{name}".replace("postgresql://", "postgresql+asyncpg://")
    with admin.connect() as connection:
        connection.execute(text(f"DROP DATABASE {name} WITH (FORCE)"))
    admin.dispose()


class World:
    """one organization with a group of one candidate, and an hr assigned to it"""


async def _organization(session) -> World:
    w = World()
    tag = uuid.uuid4().hex[:8]
    w.org = m.Organization(organization_name=tag, admin_email=f"{tag}@a.test", admin_password_hash="x")
    session.add(w.org)
    await session.flush()
    w.hr = m.OrganizationUser(organization_id=w.org.id, email=f"hr-{tag}@a.test", password_hash="x",
                              first_name="H", last_name="R", role="hr")
    project = m.Project(organization_id=w.org.id, name="p")
    session.add_all([w.hr, project])
    await session.flush()
    w.position = m.Position(project_id=project.id, organization_id=w.org.id, job_title=f"Engineer {tag}")
    session.add(w.position)
    await session.flush()
    w.group = m.CandidateGroup(position_id=w.position.id, organization_id=w.org.id, group_name="g",
                               assigned_hr_id=w.hr.id)
    w.candidate = m.CandidateProfile(organization_id=w.org.id, email=f"c-{tag}@a.test", full_name=f"Cand {tag}",
                                     password_hash="secret-hash")
    session.add_all([w.group, w.candidate])
    await session.flush()
    w.stage = m.GroupStageConfig(group_id=w.group.id, organization_id=w.org.id, stage_type="assessment",
                                 stage_order=1, state="active")
    w.application = m.CandidateApplication(candidate_id=w.candidate.id, position_id=w.position.id,
                                           group_id=w.group.id, organization_id=w.org.id,
                                           resume_url="https://files.test/cv?sig=abc")
    session.add_all([w.stage, w.application])
    await session.commit()
    return w


@pytest_asyncio.fixture
async def env(database_url):
    engine = create_async_engine(database_url, poolclass=NullPool)

    async def override():
        async with AsyncSession(engine, expire_on_commit=False) as session:
            yield session

    app.dependency_overrides[get_db] = override
    async with AsyncSession(engine, expire_on_commit=False) as session:
        mine, other = await _organization(session), await _organization(session)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as client:
            yield client, session, mine, other
    app.dependency_overrides.pop(get_db, None)
    await engine.dispose()


def jwt_for(w):
    return {"Authorization": f"Bearer {create_access_token(w.hr.id, extra_data={'role': 'hr'})}"}


async def make_token(client, w, scope="decide"):
    response = await client.post(f"{API}/mcp/tokens", json={"name": "t", "scope": scope}, headers=jwt_for(w))
    assert response.status_code == 201, response.text
    body = response.json()
    return {"Authorization": f"Bearer {body['token']}"}, body


@pytest.mark.asyncio
async def test_token_is_stored_hashed_shown_once_and_tracks_use(env):
    client, session, mine, _ = env
    headers, created = await make_token(client, mine)
    row = (await session.exec(select(m.ApiToken).where(m.ApiToken.user_id == mine.hr.id))).one()
    assert created["token"] not in (row.token_hash, row.name)
    listed = (await client.get(f"{API}/mcp/tokens", headers=jwt_for(mine))).json()
    assert "token" not in listed[0] and listed[0]["last_used_at"] is None

    assert (await client.get(f"{API}/mcp/positions", headers=headers)).status_code == 200
    listed = (await client.get(f"{API}/mcp/tokens", headers=jwt_for(mine))).json()
    assert listed[0]["last_used_at"]


@pytest.mark.asyncio
async def test_revoked_expired_and_disabled_owner(env):
    client, session, mine, other = env
    headers, created = await make_token(client, mine)
    url = f"{API}/mcp/positions"
    # someone else cannot revoke it
    revoke = f"{API}/mcp/tokens/{created['id']}"
    assert (await client.delete(revoke, headers=jwt_for(other))).status_code == 404
    assert (await client.delete(revoke, headers=jwt_for(mine))).status_code == 204
    assert (await client.get(url, headers=headers)).status_code == 401

    headers, created = await make_token(client, mine)
    row = await session.get(m.ApiToken, uuid.UUID(created["id"]))
    row.expires_at = datetime.utcnow() - timedelta(minutes=1)
    session.add(row)
    await session.commit()
    assert (await client.get(url, headers=headers)).status_code == 401

    headers, _ = await make_token(client, mine)
    mine.hr.status = "inactive"
    session.add(mine.hr)
    await session.commit()
    assert (await client.get(url, headers=headers)).status_code == 401


@pytest.mark.asyncio
async def test_token_only_works_on_listed_routes_and_scopes(env):
    client, _, mine, _ = env
    headers, _ = await make_token(client, mine, "read")
    assert (await client.get(f"{API}/mcp/tokens", headers=headers)).status_code == 403
    assert (await client.get(f"{API}/mcp/pending-actions", headers=headers)).status_code == 403
    assert (await client.get(f"{API}/settings", headers=headers)).status_code == 403
    note = {"kind": "note", "application_id": str(mine.application.id), "content": "hi"}
    assert (await client.post(f"{API}/mcp/pending-actions", json=note, headers=headers)).status_code == 403
    # a signed in person has no token id, so cannot write activity
    assert (await client.post(f"{API}/mcp/activity", json={"tool": "x"}, headers=jwt_for(mine))).status_code == 403
    assert (await client.post(f"{API}/mcp/activity", json={"tool": "x"}, headers=headers)).status_code == 204


@pytest.mark.asyncio
async def test_reads_stay_inside_the_organization(env):
    client, _, mine, other = env
    headers, _ = await make_token(client, mine, "read")
    positions = (await client.get(f"{API}/mcp/positions", headers=headers)).text
    assert mine.position.job_title in positions and other.position.job_title not in positions
    attention = (await client.get(f"{API}/mcp/attention", headers=headers)).json()
    assert [g["group_id"] for g in attention["groups"]] == [str(mine.group.id)]
    candidates = (await client.get(f"{API}/candidates", headers=headers)).text
    assert other.candidate.full_name not in candidates

    summary = await client.get(f"{API}/mcp/candidates/{mine.candidate.id}", headers=headers)
    assert summary.status_code == 200
    assert "secret-hash" not in summary.text and "sig=abc" not in summary.text
    for url in (f"{API}/mcp/candidates/{other.candidate.id}", f"{API}/mcp/groups/{other.group.id}"):
        assert (await client.get(url, headers=headers)).status_code == 404


@pytest.mark.asyncio
async def test_pending_decision_and_note_flow(env):
    client, session, mine, other = env
    headers, _ = await make_token(client, mine)
    url = f"{API}/mcp/pending-actions"
    decision = {"kind": "decision", "group_id": str(mine.group.id), "stage": "assessment",
                "application_ids": [str(mine.application.id)], "decision": "rejected", "reason": "weak"}

    assert (await client.post(url, json={**decision, "reason": " "}, headers=headers)).status_code == 400
    foreign = {**decision, "application_ids": [str(other.application.id)]}
    assert (await client.post(url, json=foreign, headers=headers)).status_code == 404
    foreign = {**decision, "group_id": str(other.group.id)}
    assert (await client.post(url, json=foreign, headers=headers)).status_code == 404

    created = await client.post(url, json=decision, headers=headers)
    assert created.status_code == 201 and created.json()["status"] == "pending"
    note = {"kind": "note", "application_id": str(mine.application.id), "content": "call them"}
    note_id = (await client.post(url, json=note, headers=headers)).json()["id"]

    # preparing changes nothing, and the token cannot confirm
    notes = select(m.RecruiterNote).where(m.RecruiterNote.application_id == mine.application.id)
    assert not (await session.exec(notes)).all()
    assert (await client.post(f"{url}/{note_id}/confirm", headers=headers)).status_code == 403
    assert (await client.post(f"{url}/{note_id}/confirm", headers=jwt_for(other))).status_code == 404

    listed = (await client.get(url, headers=jwt_for(mine))).json()
    assert len(listed) == 2 and listed[0]["candidates"] == [mine.candidate.full_name]
    assert (await client.post(f"{url}/{note_id}/confirm", headers=jwt_for(mine))).status_code == 204
    assert (await client.post(f"{url}/{note_id}/confirm", headers=jwt_for(mine))).status_code == 409
    assert [n.content for n in (await session.exec(notes)).all()] == ["call them"]
    discard = f"{url}/{created.json()['id']}/discard"
    assert (await client.post(discard, headers=jwt_for(mine))).status_code == 204
    assert (await client.get(url, headers=jwt_for(mine))).json() == []
