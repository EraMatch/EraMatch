"""Grading writes: submit first, score later, and every failure stays visible."""
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text

from app.api.v1 import candidate_assessment
from app.models import (
    AIInterviewConfig,
    CandidateAnswer,
    CandidateAssignedQuestion,
    GradingCheckSet,
    InterviewResponse,
    LiV2Bank,
    LiV2Rubric,
    LiV2Session,
    OngoingAssessment,
    OngoingInterview,
)
from app.integrations import llm
from app.services import results
from app.services.grading import store
from app.services.live_interview import judge

pytestmark = pytest.mark.asyncio


# ── assessment ───────────────────────────────────────────────────────────────


async def attempt(world, *questions, max_points=20):
    """A running attempt. Each question is (type, correct answer, answer or none when skipped)."""
    person = await world.person()
    session = await world.add(
        OngoingAssessment(
            assessment_id=world.assessment.id,
            application_id=person.id,
            organization_id=world.org.id,
            assigned_questions={},
            status="in_progress",
            started_at=results.now(),
            max_points=max_points,
        )
    )
    # the question bank is not part of these tests
    await world.db.execute(text("SET session_replication_role = replica"))
    for order, (kind, correct, answer) in enumerate(questions, start=1):
        assigned = await world.add(
            CandidateAssignedQuestion(
                session_id=session.id,
                section_id=uuid4(),
                question_snapshot={"question_type": kind, "question_text": "q", "correct_answer": correct},
                display_order=order,
            )
        )
        if answer is not None:
            await world.add(
                CandidateAnswer(
                    session_id=session.id,
                    question_id=uuid4(),
                    question_order=order,
                    answer_data=answer,
                    points_max=10,
                    assignment_id=assigned.id,
                )
            )
    await world.db.execute(text("SET session_replication_role = DEFAULT"))
    await results.mark_started(world.db, person.id, world.stages["assessment"].stage_id, session.id, "assessment")
    await world.db.commit()
    return person, session


async def approve(world):
    checks = [{"id": str(i), "text": f"check {i}", "weight": 1} for i in range(1, 6)]
    await world.add(
        GradingCheckSet(
            organization_id=world.org.id,
            question_hash=store.question_hash("q"),
            question_text="q",
            version=1,
            status="approved",
            checks=checks,
        )
    )
    await world.db.commit()


def model_says(monkeypatch, met: int, quote: str = "answer"):
    """Only the model is replaced: it finds this many of the five checks met."""

    async def complete(task, messages, **kwargs):
        verdicts = [
            {"id": str(i), "verdict": "met" if i <= met else "not_met", "quote": quote if i <= met else ""}
            for i in range(1, 6)
        ]
        return {"data": {"checks": verdicts}, "provider": "fake", "model": task}

    monkeypatch.setattr(llm, "complete", complete)


def model_fails(monkeypatch, error=llm.AIUnavailable):
    async def complete(*args, **kwargs):
        raise error("down")

    monkeypatch.setattr(llm, "complete", complete)


RIGHT = ("mcq", {"correct_index": 1}, {"selected_option": 1})
ESSAY = ("essay", {}, {"text": "an answer that is long enough to be graded", "answer": "an answer"})


async def test_submit_saves_no_score_until_grading_is_done(world, api, monkeypatch):
    await approve(world)
    person, session = await attempt(world, RIGHT, ESSAY)
    later = []

    async def not_yet(session_id):
        later.append(session_id)

    grade = candidate_assessment._background_grade_session
    monkeypatch.setattr(candidate_assessment, "_background_grade_session", not_yet)
    async with api(candidate=person.profile) as client:
        response = await client.post(
            "/assessment/submit", json={"session_id": str(session.id), "answers": []}
        )
    assert response.status_code == 200, response.text
    assert response.json() == {"message": "Assessment submitted."}
    p = await world.progress(person)
    assert (p.status, p.grading_status, p.score, p.passed) == ("completed", "grading", None, None)
    assert [UUID(str(i)) for i in later] == [session.id]

    model_says(monkeypatch, met=4)
    await grade(session.id)
    p = await world.progress(person)
    assert (p.grading_status, float(p.score), p.passed) == ("graded", 90.0, True)


async def test_a_failed_essay_leaves_the_stage_without_a_score_and_can_be_retried(world, monkeypatch):
    await approve(world)
    person, session = await attempt(world, RIGHT, ESSAY)
    model_fails(monkeypatch)
    await candidate_assessment._background_grade_session(session.id)
    p = await world.progress(person)
    assert (p.grading_status, p.score, p.passed) == ("grading_failed", None, None)
    assert p.grading_error == "1 of 2 answers could not be graded"
    model_says(monkeypatch, met=3)
    await candidate_assessment._background_grade_session(session.id)
    p = await world.progress(person)
    assert (p.grading_status, float(p.score), p.grading_error) == ("graded", 80.0, None)


async def test_an_essay_without_approved_checks_waits_for_a_person(world, monkeypatch):
    person, session = await attempt(world, RIGHT, ESSAY)
    model_says(monkeypatch, met=5)
    await candidate_assessment._background_grade_session(session.id)
    p = await world.progress(person)
    assert (p.grading_status, p.score) == ("needs_review", None)
    assert p.grading_meta["review_reason"] == "checks_not_approved"
    assert p.grading_error == "1 of 2 answers need a person to grade them"


async def test_a_question_without_a_key_needs_a_person(world):
    person, session = await attempt(world, RIGHT, ("mcq", {}, {"selected_option": 0}))
    await candidate_assessment._background_grade_session(session.id)
    p = await world.progress(person)
    assert (p.grading_status, p.score) == ("needs_review", None)


async def test_a_crash_in_grading_is_a_failure(world, monkeypatch):
    person, session = await attempt(world, RIGHT)

    async def crash(*args):
        raise RuntimeError("boom")

    monkeypatch.setattr(candidate_assessment, "auto_grade_answers", crash)
    await candidate_assessment._background_grade_session(session.id)
    p = await world.progress(person)
    assert (p.grading_status, p.score) == ("grading_failed", None)


async def test_skipped_questions_count_as_zero(world):
    person, session = await attempt(world, RIGHT, ("mcq", {"correct_index": 1}, None))
    await candidate_assessment._background_grade_session(session.id)
    assert float((await world.progress(person)).score) == 50.0


async def test_an_expired_attempt_is_graded_the_same_way(world, sessions):
    person, session = await attempt(world, RIGHT, max_points=10)
    async with sessions() as other:
        await candidate_assessment.finalize_expired_assessment_session(other, session.id)
    p = await world.progress(person)
    assert (p.grading_status, float(p.score)) == ("graded", 100.0)


# ── recorded interview ───────────────────────────────────────────────────────


async def interview(world, *answers, assigned=2):
    person = await world.person(stage="ai_interview")
    config = await world.add(
        AIInterviewConfig(
            organization_id=world.org.id,
            title="interview",
            interview_type="recorded",
            questions={"items": [{"id": f"q{i}"} for i in range(1, assigned + 1)]},
        )
    )
    session = await world.add(
        OngoingInterview(
            config_id=config.config_id,
            application_id=person.id,
            organization_id=world.org.id,
            interview_type="recorded",
            status="completed",
        )
    )
    rows = []
    for order, (status, score) in enumerate(answers, start=1):
        rows.append(
            await world.add(
                InterviewResponse(
                    session_id=session.session_id,
                    question_id=f"q{order}",
                    question_order=order,
                    question_text="q",
                    video_url="/static/v.webm",
                    processing_status=status,
                    ai_score=None if score is None else Decimal(score),
                )
            )
        )
    await world.db.commit()
    return person, session, rows


@pytest.mark.parametrize(
    "answers, status, score",
    [
        ([("completed", 80), ("completed", 60)], "graded", 70.0),
        ([("completed", 80)], "graded", 40.0),  # the skipped question counts
        ([("completed", 80), ("processing", None)], "grading", None),
        ([("completed", 80), ("failed", None)], "grading_failed", None),
        ([], "needs_review", None),
    ],
)
async def test_interview_total(world, answers, status, score):
    person, session, _ = await interview(world, *answers)
    assert await results.record_interview(world.db, session.session_id) == status
    await world.db.commit()
    p = await world.progress(person, "ai_interview")
    assert (p.grading_status, results.effective_score(p)) == (status, score)


async def run_worker(monkeypatch, database_url, response, **replies):
    """The real worker code with only the ai service replaced."""
    import asyncio

    import httpx
    import psycopg2

    from app.core.config import settings
    from worker.tasks import video

    monkeypatch.setattr(settings, "DATABASE_URL", database_url)
    monkeypatch.setattr(
        video, "_get_db_conn", lambda: psycopg2.connect(database_url.replace("+asyncpg", ""))
    )
    monkeypatch.setattr(video, "log_debug", lambda *a: None)

    def answer(request):
        for part, reply in replies.items():
            if part in request.url.path:
                return httpx.Response(reply[0], json=reply[1])
        return httpx.Response(500)

    real = httpx.Client
    monkeypatch.setattr(video.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(answer)))
    await asyncio.to_thread(video.process_video_logic, str(response.response_id), "http://x/v.webm", "q")


SPOKEN = (200, {"transcript": "hello", "confidence": 0.9})


@pytest.mark.parametrize(
    "replies",
    [
        {"transcribe": (500, {})},
        {"transcribe": (200, {"transcript": " "})},
    ],
)
async def test_worker_failure_is_not_a_score(world, monkeypatch, database_url, replies):
    person, session, rows = await interview(world, ("completed", 80), ("pending", None))
    from worker.tasks.video import GradingFailed

    with pytest.raises(GradingFailed):
        await run_worker(monkeypatch, database_url, rows[1], **replies)
    await world.db.refresh(rows[1])
    assert (rows[1].processing_status, rows[1].ai_score) == ("failed", None)
    p = await world.progress(person, "ai_interview")
    assert (p.grading_status, p.score) == ("grading_failed", None)


@pytest.mark.parametrize("error", [llm.AIUnavailable, llm.AIInvalidOutput])
async def test_a_model_failure_keeps_the_transcript_and_gives_no_score(world, monkeypatch, database_url, error):
    await approve(world)
    person, session, rows = await interview(world, ("completed", 80), ("pending", None))
    model_fails(monkeypatch, error)
    await run_worker(monkeypatch, database_url, rows[1], transcribe=SPOKEN)
    await world.db.refresh(rows[1])
    assert (rows[1].transcript, rows[1].ai_score) == ("hello", None)
    p = await world.progress(person, "ai_interview")
    assert (p.grading_status, p.score) == ("grading_failed", None)


async def test_the_last_worker_brings_the_total(world, monkeypatch, database_url):
    await approve(world)
    person, session, rows = await interview(world, ("completed", 80), ("pending", None))
    model_says(monkeypatch, met=3, quote="hello")
    await run_worker(monkeypatch, database_url, rows[1], transcribe=SPOKEN)
    p = await world.progress(person, "ai_interview")
    assert (p.grading_status, float(p.score)) == ("graded", 70.0)


# ── live interview ───────────────────────────────────────────────────────────


async def live(world, transcript):
    person = await world.person(stage="live_interview")
    ids = dict(group_id=world.group.id, organization_id=world.org.id)
    rubric = await world.add(
        LiV2Rubric(
            **ids,
            dimensions=[
                {"dimension_id": "d1", "name": "Depth", "weight": 0.5, "anchors": {}},
                {"dimension_id": "d2", "name": "Testing", "weight": 0.5, "anchors": {}},
            ],
        )
    )
    bank = await world.add(LiV2Bank(**ids, rubric_id=rubric.id, items=[]))
    session = await world.add(
        LiV2Session(
            **ids,
            candidate_id=person.profile.id,
            application_id=person.id,
            rubric_id=rubric.id,
            bank_id=bank.id,
            transcript=transcript,
        )
    )
    await results.mark_started(world.db, person.id, world.stages["live_interview"].stage_id, session.id)
    await world.db.commit()
    return person, session


TALK = [{"role": "interviewer", "text": "why?"}, {"role": "candidate", "text": "because of the index"}] * 2


@pytest.mark.parametrize("transcript", [[], TALK])
async def test_live_failure_is_not_a_score(world, monkeypatch, transcript):
    monkeypatch.delenv("JUDGE_MOCK_LLM", raising=False)

    class Down:
        async def ainvoke(self, *args, **kwargs):
            raise RuntimeError("model is down")

    monkeypatch.setattr(judge, "get_llm", lambda *args, **kwargs: Down())
    person, session = await live(world, transcript)
    await judge.run_judge_pipeline(str(session.id))
    p = await world.progress(person, "live_interview")
    assert (p.grading_status, p.score, p.passed) == ("grading_failed", None, None)
    left = await world.db.scalar(
        text("SELECT count(*) FROM li_v2_evaluations WHERE session_id = :s"), {"s": session.id}
    )
    assert left == 0


async def test_live_total_leaves_out_topics_nobody_asked_about(world, monkeypatch):
    person, session = await live(world, TALK)
    monkeypatch.delenv("JUDGE_MOCK_LLM", raising=False)
    found = {"d1": {"score": 2, "weight": 0.5, "anchor_matched": "proficient", "dimension_name": "Depth"}}
    _, overall, _ = judge._phase_c_score(found, [{"dimension_id": "d1"}, {"dimension_id": "d2"}])
    dimensions = [{"dimension_id": "d1", "name": "Depth"}, {"dimension_id": "d2", "name": "Testing"}]
    await judge._record_total(world.db, session, overall, found, dimensions, "m")
    p = await world.progress(person, "live_interview")
    assert (float(p.score), p.passed, float(p.pass_mark)) == (50.0, True, 50.0)
    assert p.grading_meta["unasked"] == ["Testing"]
    await judge._record_total(world.db, session, None, {}, dimensions, "m")
    p = await world.progress(person, "live_interview")
    assert (p.grading_status, p.score) == ("needs_review", None)


# ── the candidate's side of the stage ────────────────────────────────────────


async def test_work_can_not_be_submitted_after_the_stage_closed(world, api):
    person, session = await attempt(world, RIGHT)
    await results.close_stage(world.db, world.hr, world.group, "assessment", preview=False)
    await world.db.commit()
    async with api(candidate=person.profile) as client:
        response = await client.post("/assessment/submit", json={"session_id": str(session.id), "answers": []})
    assert response.status_code == 400
    assert (await world.progress(person)).grading_status == "not_completed"


async def test_extra_time_opens_a_closed_interview(world, api):
    person = await world.person(stage="ai_interview")
    config = await world.add(
        AIInterviewConfig(
            organization_id=world.org.id,
            title="interview",
            interview_type="recorded",
            questions={"items": [{"id": "q1", "text": "q"}]},
        )
    )
    world.stages["ai_interview"].config_id = config.config_id
    await results.close_stage(world.db, world.hr, world.group, "ai_interview", preview=False)
    await world.db.commit()

    async def start():
        async with api(candidate=person.profile) as client:
            version = (await client.get("/candidate/consent")).json()["version"]
            await client.post("/candidate/consent", json={"version": version})
            return await client.post("/interview/start", json={"config_id": str(config.config_id)})

    assert (await start()).status_code >= 400
    await results.extend(world.db, world.hr, world.group, "ai_interview", [person.id], 2)
    await world.db.commit()
    started = await start()
    assert started.status_code == 200, started.text
    p = await world.progress(person, "ai_interview")
    assert (p.status, p.grading_status) == ("in_progress", "in_progress")

    async with api(candidate=person.profile) as client:
        done = await client.post("/interview/complete", json={"session_id": started.json()["session_id"]})
    assert done.status_code == 200, done.text
    p = await world.progress(person, "ai_interview")
    assert (p.grading_status, p.score, p.passed) == ("needs_review", None, None)


def _keys(value):
    if isinstance(value, dict):
        for key, inner in value.items():
            yield key
            yield from _keys(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from _keys(inner)


async def test_candidate_pages_carry_no_grading(world, api):
    from app.models import LiV2Evaluation
    from tests.unit.test_candidate_responses import HIDDEN

    spoken, session, rows = await interview(world, ("completed", 80), ("completed", 60))
    rows[0].ai_feedback = {"feedback": "secret words", "criteria_scores": [1]}
    await results.record_interview(world.db, session.session_id)
    talked, live_session = await live(world, TALK)
    live_session.state = "completed"
    await world.add(
        LiV2Evaluation(
            session_id=live_session.id,
            organization_id=world.org.id,
            overall_score_pct=42,
            auto_verdict="fail",
            judged_at=results.now(),
        )
    )
    await results.record_grading(
        world.db, talked.id, world.stages["live_interview"].stage_id, "graded", 42, meta={"language": "en"}
    )
    for kind in ("ai_interview", "live_interview"):
        await world.set_state(kind, "active")
    pages = [
        (spoken, [f"/interview/status/{session.session_id}", "/candidate/home", "/candidate/assessments"]),
        (talked, ["/candidate/live-interview-v2/session", "/candidate/home", "/candidate/outcomes"]),
    ]
    for person, urls in pages:
        async with api(candidate=person.profile) as client:
            for url in urls:
                response = await client.get(url)
                assert response.status_code == 200, response.text
                assert response.json(), url
                assert not HIDDEN & set(_keys(response.json())), url
                assert "secret words" not in response.text
