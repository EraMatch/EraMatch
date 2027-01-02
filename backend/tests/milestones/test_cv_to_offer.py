"""
One person from an uploaded CV to hired, only through the pages people use.
A second person drops out at the first stage, so the numbers have something to tell apart.
"""
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.models import (
    AIInterviewConfig,
    Assessment,
    AssessmentSection,
    CandidateApplication,
    CandidateProfile,
    Hire,
    InterviewResponse,
    LiV2Bank,
    LiV2Rubric,
    LiV2Session,
    QuestionBank,
    SectionQuestionPool,
)
from app.services.email import EmailService
from tests.milestones.conftest import sign_in

pytestmark = pytest.mark.asyncio


@pytest.fixture
def passwords(monkeypatch):
    """What the credentials email would tell each candidate."""
    sent = {}

    async def send(email, temp_password, **kwargs):
        sent[email] = temp_password
        return "sent"

    monkeypatch.setattr(EmailService, "send_group_credentials_email", staticmethod(send))
    return sent


async def test_from_cv_to_hired(portal, passwords, monkeypatch):
    w = portal.world
    monkeypatch.setenv("JUDGE_MOCK_LLM", "true")

    # cvs come in and hr groups them
    uploaded = await portal.call(
        "hr", "post", f"/recruiter/positions/{w.position.id}/candidates/upload",
        files=[("files", (f"{n}.pdf", b"%PDF-1.4", "application/pdf")) for n in ("mariam_adel", "omar_said")],
    )
    ids = {c["full_name"]: c["id"] for c in uploaded.json()["created_candidates"]}
    assert set(ids) == {"Mariam Adel", "Omar Said"}
    created = await portal.call(
        "hr", "post", f"/recruiter/positions/{w.position.id}/groups",
        json={"name": "first round", "position_id": str(w.position.id), "candidate_ids": list(ids.values())},
    )
    group_id = created.json()["id"]
    group = f"/recruiter/groups/{group_id}"
    results_path = f"{group}/results"

    async def group_status():
        listed = await portal.call("hr", "get", f"/recruiter/positions/{w.position.id}/groups")
        return next(g["status"] for g in listed.json() if g["id"] == group_id)

    # the stages are the technical recruiter's job, saving them opens the group for hr
    assert await group_status() == "On Hold"
    await portal.call(
        "tech", "patch", group, json={"filtration_flow": ["assessment", "ai-interview", "live-interview"]}
    )
    assert await group_status() == "Live"

    # what each stage asks
    assessment = await w.add(Assessment(organization_id=w.org.id, title="screening", passing_score=70))
    section = await w.add(AssessmentSection(assessment_id=assessment.id, section_order=1, question_type="mcq"))
    question = await w.add(
        QuestionBank(
            organization_id=w.org.id, question_type="mcq", question_text="pick the second",
            question_config={"options": ["a", "b"]}, correct_answer={"correct_index": 1}, points=10,
        )
    )
    await w.add(SectionQuestionPool(section_id=section.id, question_id=question.id))
    interview = await w.add(
        AIInterviewConfig(
            organization_id=w.org.id, title="interview", interview_type="recorded",
            questions={"items": [{"id": "q1", "question_text": "why us"}]},
        )
    )
    ids_of_group = {"group_id": group_id, "organization_id": w.org.id}
    rubric = await w.add(
        LiV2Rubric(**ids_of_group, state="frozen", dimensions=[{"dimension_id": "d1", "name": "Depth", "weight": 1, "anchors": {}}])
    )
    bank = await w.add(LiV2Bank(**ids_of_group, rubric_id=rubric.id, items=[], state="frozen"))
    stages = {
        s.stage_type: s
        for s in (await w.db.execute(select(w.stages["assessment"].__class__).filter_by(group_id=group_id))).scalars()
    }
    stages["assessment"].config_id = assessment.id
    stages["ai_interview"].config_id = interview.config_id
    stages["live_interview"].acceptance_criteria = {"liv2_rubric_id": str(rubric.id)}
    await w.db.commit()

    apps = {
        name: (await w.db.execute(select(CandidateApplication).filter_by(candidate_id=candidate_id))).scalars().one()
        for name, candidate_id in ids.items()
    }
    mariam, omar = apps["Mariam Adel"], apps["Omar Said"]
    signed_in = {}
    for name, candidate_id in ids.items():
        profile = await w.db.get(CandidateProfile, candidate_id)
        signed_in[name] = await sign_in(
            portal.client, "/candidate/login", username=profile.email, password=passwords[profile.email]
        )
    her = signed_in["Mariam Adel"]

    async def start(stage):
        started = await portal.call("hr", "post", f"{group}/stages/start", json={"stage": stage})
        return started.json()["invitations_sent"]

    async def finish(stage, app, decision, **extra):
        body = {"stage": stage, "application_ids": [str(app.id)]}
        await portal.call("hr", "post", f"{results_path}/decisions", json={**body, "decision": decision, **extra})
        await portal.call("hr", "post", f"{results_path}/send", json=body)

    async def state(headers):
        return (await portal.call(headers, "get", "/candidate/outcomes")).json()[0]["state"]

    # assessment
    assert await start("assessment") == 2
    for name, choice in (("Mariam Adel", 1), ("Omar Said", 0)):
        terms = await portal.call(signed_in[name], "get", "/candidate/consent")
        await portal.call(signed_in[name], "post", "/candidate/consent", json={"version": terms.json()["version"]})
        opened = await portal.call(
            signed_in[name], "post", "/assessment/start",
            json={"assessment_id": str(assessment.id), "stage_id": str(stages["assessment"].stage_id)},
        )
        session_id = opened.json()["session_id"]
        await portal.call(
            signed_in[name], "post", "/assessment/answer",
            json={"session_id": session_id, "question_id": str(question.id), "answer_data": {"selected_option": choice}},
        )
        await portal.call(signed_in[name], "post", "/assessment/submit", json={"session_id": session_id})
    assert await state(her) == "under_review"
    await portal.call("hr", "post", f"{group}/stages/close", json={"stage": "assessment"})
    await finish("assessment", mariam, "advanced")
    await finish("assessment", omar, "rejected", reason="below the mark")
    assert await state(her) == "next_stage"
    assert await state(signed_in["Omar Said"]) == "not_selected"

    # recorded interview, the answer arrives graded as the worker leaves it
    assert await start("ai_interview") == 1
    opened = await portal.call(her, "post", "/interview/start", json={"config_id": str(interview.config_id)})
    session_id = opened.json()["session_id"]
    await w.add(
        InterviewResponse(
            session_id=session_id, question_id="q1", question_text="why us", question_order=1,
            ai_score=80, processing_status="completed",
        )
    )
    await w.db.commit()
    await portal.call(her, "post", "/interview/complete", json={"session_id": session_id})
    await portal.call("hr", "post", f"{group}/stages/close", json={"stage": "ai_interview"})
    await finish("ai_interview", mariam, "advanced")

    # live interview, ended by the agent with the service key
    from app.core.config import settings

    assert await start("live_interview") == 1
    live = await w.add(
        LiV2Session(
            **ids_of_group, candidate_id=mariam.candidate_id, application_id=mariam.id, rubric_id=rubric.id,
            bank_id=bank.id,
        )
    )
    await w.db.commit()
    said = "I would measure first, then change one thing and compare the numbers before and after."
    await portal.call(
        {"X-Service-Key": settings.AI_SERVICE_KEY}, "post", f"/live-interview-v2/session/{live.id}/complete",
        json={"transcript": [{"role": r, "text": said} for r in ("interviewer", "candidate", "interviewer", "candidate")]},
    )
    live_result = (await portal.call("hr", "get", f"{results_path}?stage=live_interview")).json()["items"][0]
    assert live_result["grading_status"] == "graded", live_result
    await portal.call("hr", "post", f"{group}/stages/close", json={"stage": "live_interview"})
    await finish("live_interview", mariam, "advanced")

    # offer, answer, hire
    await portal.call(
        "hr", "post", f"{group}/offers/send",
        json={"application_ids": [str(mariam.id)], "email_subject": "offer", "email_body": "welcome"},
    )
    assert await state(her) == "offer"
    offer = (await portal.call("hr", "get", f"{group}/offers")).json()[0]
    hired_path = f"{group}/offers/{offer['id']}/hired"
    await portal.call("hr", "post", hired_path, expect=422)
    await portal.call(
        signed_in["Omar Said"], "post", f"/candidate/offers/{offer['id']}/respond", expect=404, json={"accept": True}
    )
    await portal.call(her, "post", f"/candidate/offers/{offer['id']}/respond", json={"accept": True})
    await portal.call("admin", "post", hired_path)
    await portal.call("admin", "post", hired_path)

    # history, numbers and the candidate's view tell the same story
    history = (await portal.call("hr", "get", f"{results_path}/history/{mariam.id}")).json()["items"]
    told = [(h["type"], h["stage"], h["to_value"]) for h in reversed(history)]
    for stage in ("assessment", "ai_interview", "live_interview"):
        assert told.index(("decision", stage, "advanced")) < told.index(("outcome_sent", stage, "advanced"))
    assert [t[2] for t in told if t[0] == "offer"] == ["sent", "accepted"]
    assert len((await w.db.execute(select(Hire).filter_by(application_id=mariam.id))).scalars().all()) == 1
    assert (await w.db.get(CandidateApplication, mariam.id, populate_existing=True)).status == "hired"

    view = (await portal.call("admin", "get", f"/analytics/position?position_id={w.position.id}")).json()
    counts = {m["key"]: m["people_count"] for s in view["sections"] for m in s["metrics"]}
    assert {k: counts[k] for k in (
        "applied", "grouped", "reached:assessment", "advanced:assessment", "reached:ai_interview",
        "advanced:ai_interview", "reached:live_interview", "advanced:live_interview", "offered", "hired",
    )} == {
        "applied": 2, "grouped": 2, "reached:assessment": 2, "advanced:assessment": 1, "reached:ai_interview": 1,
        "advanced:ai_interview": 1, "reached:live_interview": 1, "advanced:live_interview": 1,
        "offered": 1, "hired": 1,
    }
    behind = await portal.call(
        "admin", "get", f"/analytics/people?view=position&key=hired&position_id={w.position.id}"
    )
    assert [p["name"] for p in behind.json()["people"]] == ["Mariam Adel"]
    dashboard = (await portal.call("hr", "get", "/recruiter/analytics")).json()
    assert dashboard["overview"]["totalCandidates"] == 2
    assert await state(her) not in ("under_review", "not_selected", "submitted")
