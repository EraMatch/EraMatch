"""
What a candidate gets by email, read from a real mail server while hr uses the app.
"""
import re
from urllib.parse import parse_qs, urlparse

import pytest
from sqlmodel import select

from app.models import Assessment, CandidateProfile, EmailLog, GroupStageConfig
from app.services import results
from app.services.cv_ingestion import CVIngestionService
from tests.inbox import inbox  # noqa: F401
from tests.milestones.conftest import password_hash, sign_in

pytestmark = pytest.mark.asyncio

MONA = "mona.adel@mail.example.com"


@pytest.fixture
def outbox(inbox, monkeypatch, sessions):  # noqa: F811
    """here the emails are really sent, to the test inbox."""
    monkeypatch.setattr(results, "async_session_factory", sessions)
    return inbox


async def test_from_the_cv_to_the_invitation(portal, outbox, tmp_path, monkeypatch):
    w = portal.world
    monkeypatch.chdir(tmp_path)  # the cv is stored under the current folder
    cv = tmp_path / "1_mona.pdf"
    cv.write_bytes(b"%PDF-1.4")
    await CVIngestionService(w.db).handle_async_parse_result(
        str(w.org.id), str(w.position.id), str(cv), "success", {"email": MONA, "full_name": "Mona Adel"}, None
    )
    mona = (await w.db.execute(select(CandidateProfile).where(CandidateProfile.email == MONA))).scalars().one()
    assert outbox.messages == []

    created = await portal.call(
        "hr", "post", f"/recruiter/positions/{w.position.id}/groups",
        json={"name": "first round", "position_id": str(w.position.id), "candidate_ids": [str(mona.id)]},
    )
    group_id = created.json()["id"]
    [credentials] = outbox.to(MONA)
    username, password = re.findall(r"<code>(.*?)</code>", credentials)
    await sign_in(portal.client, "/candidate/login", username=username, password=password)

    group = f"/recruiter/groups/{group_id}"
    await portal.call("tech", "patch", group, json={"filtration_flow": ["assessment"]})
    assessment = await w.add(Assessment(organization_id=w.org.id, title="screening", passing_score=70))
    stage = (await w.db.execute(select(GroupStageConfig).filter_by(group_id=group_id))).scalars().one()
    stage.config_id = assessment.id
    await w.db.commit()
    started = await portal.call("hr", "post", f"{group}/stages/start", json={"stage": "assessment"})
    assert started.json()["invitations_sent"] == 1

    _, invitation = outbox.to(MONA)
    for message in (credentials, invitation):
        assert 'href="https://candidates.test/login"' in message
    logs = await w.db.execute(select(EmailLog.status).where(EmailLog.recipient_email == MONA))
    assert logs.scalars().all() == ["sent", "sent"]


def reset_tokens(message) -> dict[str, str]:
    """username: token, for every account in a reset email."""
    links = re.findall(r'username <code>(.*?)</code><br><a href="https://candidates\.test(/reset-password\?.*?)"', message)
    return {username: parse_qs(urlparse(link).query)["token"][0] for username, link in links}


async def test_a_forgotten_password(portal, elsewhere, outbox):
    """the same person was invited by two companies."""
    sara = "sara.nabil@mail.example.com"
    for place, username in ((portal, "sara-one"), (elsewhere, "sara-two")):
        person = (await place.world.person(name="Sara Nabil")).profile
        person.email, person.username, person.password_hash = sara, username, password_hash()
        await place.world.db.commit()

    async def ask(email, expect=200):
        return await portal.call(None, "post", "/candidate/forgot-password", expect=expect, json={"email": email})

    async def reset(token, password="a new password", expect=200):
        await portal.call(None, "post", "/candidate/reset-password", expect=expect, json={"token": token, "password": password})

    async def login(username, password, expect=200):
        await portal.call(None, "post", "/candidate/login", expect=expect, json={"username": username, "password": password})

    # nobody can find out who applied
    assert (await ask("nobody@mail.example.com")).json() == (await ask(sara.upper())).json()
    [message] = outbox.to(sara)
    tokens = reset_tokens(message)
    assert set(tokens) == {"sara-one", "sara-two"}
    first, second = tokens["sara-one"], tokens["sara-two"]

    await reset(first[:-2] + "xx", expect=401)
    await reset(first, "short", expect=422)
    await reset(first, "\u0645" * 40, expect=422)
    for _ in range(5):
        await login("sara-one", "wrong", expect=401)
    await reset(first)
    await login("sara-one", "a new password")  # the wrong attempts are forgotten
    await reset(first, "another password", expect=401)
    await login("sara-two", "a new password", expect=401)  # the other company is its own account
    await reset(second)
    await login("sara-two", "a new password")

    # a login token is not a reset link, and a reset link is not a login
    signed_in = await portal.client.post("/candidate/login", json={"username": "sara-one", "password": "a new password"})
    await reset(signed_in.json()["access_token"], expect=401)
    await portal.call({"Authorization": f"Bearer {second}"}, "get", "/candidate/me", expect=401)

    for _ in range(4):
        await ask(sara)
    await ask(sara, expect=429)
    assert len(outbox.to(sara)) == 5
