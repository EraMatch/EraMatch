"""
What a candidate gets by email, read from a real mail server while hr uses the app.
"""
import re

import pytest
from sqlmodel import select

from app.models import Assessment, CandidateProfile, EmailLog, GroupStageConfig
from app.services import results
from app.services.cv_ingestion import CVIngestionService
from tests.inbox import inbox  # noqa: F401
from tests.milestones.conftest import sign_in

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
