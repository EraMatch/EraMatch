"""
Scores that must not be made up: unanswered questions, code without tests, offers out of order.
"""
from uuid import uuid4

import pytest

from app.models import (
    AIInterviewConfig,
    CandidateAssignedQuestion,
    InterviewResponse,
    OngoingAssessment,
    OngoingInterview,
    QuestionBank,
)
from app.services import results

pytestmark = pytest.mark.asyncio


async def interview(portal, answers):
    """Three questions were assigned. Each answer is (score, processing status)."""
    w = portal.world
    person = await w.person(stage="ai_interview")
    config = await w.add(
        AIInterviewConfig(
            organization_id=w.org.id, title="interview", interview_type="recorded",
            questions={"items": [{"id": f"q{i}", "question_text": f"q{i}"} for i in (1, 2, 3)]},
        )
    )
    session = await w.add(
        OngoingInterview(
            config_id=config.config_id, application_id=person.id, organization_id=w.org.id,
            interview_type="recorded", status="in_progress",
        )
    )
    for order, (score, status) in enumerate(answers, start=1):
        await w.add(
            InterviewResponse(
                session_id=session.session_id, question_id=f"q{order}", question_text=f"q{order}",
                question_order=order, ai_score=score, processing_status=status,
            )
        )
    await results.mark_started(w.db, person.id, w.stages["ai_interview"].stage_id, session.session_id, "ai_interview")
    await w.db.commit()
    candidate = await portal.candidate(person)
    await portal.call(candidate, "post", "/interview/complete", json={"session_id": str(session.session_id)})
    return await w.progress(person, "ai_interview")


@pytest.mark.parametrize(
    "answers, status, score",
    [
        ([(90, "completed")], "graded", 30),  # two skipped questions count as zero
        ([(90, "completed"), (None, "failed"), (None, "failed")], "grading_failed", None),
        ([(90, "completed"), (None, "processing")], "grading", None),
    ],
)
async def test_an_interview_total_is_over_every_assigned_question(portal, answers, status, score):
    p = await interview(portal, answers)
    assert p.grading_status == status
    assert (None if p.ai_score is None else float(p.ai_score)) == score


async def test_code_with_no_tests_waits_for_a_person(portal):
    w = portal.world
    person = await w.person()
    candidate = await portal.candidate(person)
    attempt = await w.add(
        OngoingAssessment(
            assessment_id=w.assessment.id, application_id=person.id, organization_id=w.org.id,
            assigned_questions={}, status="in_progress", started_at=results.now(), max_points=10,
        )
    )
    question = await w.add(
        QuestionBank(organization_id=w.org.id, question_type="coding", question_text="add two numbers",
                     question_config={"test_cases": []}, points=10)
    )
    await w.add(
        CandidateAssignedQuestion(
            session_id=attempt.id, section_id=uuid4(), display_order=1,
            question_snapshot={"question_id": str(question.id), "question_type": "coding",
                               "question_text": "add two numbers", "question_config": {"test_cases": []}},
        )
    )
    await results.mark_started(w.db, person.id, w.stages["assessment"].stage_id, attempt.id, "assessment")
    await w.db.commit()
    await portal.call(
        candidate, "post", "/assessment/answer",
        json={"session_id": str(attempt.id), "question_id": str(question.id),
              "answer_data": {"code": "anything at all", "language": "python"}},
    )
    await portal.call(candidate, "post", "/assessment/submit", json={"session_id": str(attempt.id)})

    p = await w.progress(person)
    assert (p.grading_status, p.ai_score, p.score, p.passed) == ("needs_review", None, None, None)


async def test_an_offer_needs_the_last_stage_and_a_person_of_this_group(portal):
    w = portal.world
    person = await w.person(95)
    offer = {"application_ids": [str(person.id)], "email_subject": "offer", "email_body": "welcome"}
    path = f"/recruiter/groups/{w.group.id}/offers/send"
    await portal.call("hr", "post", path, expect=400, json=offer)
    await portal.call("hr", "post", path, expect=400, json={**offer, "application_ids": [str(uuid4())]})
    assert await w.status(person) == "screening"
    assert (await portal.call("hr", "get", f"/recruiter/groups/{w.group.id}/offers")).json() == []
