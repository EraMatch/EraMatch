"""grading against a real database: approval per organization, essays and transcripts.

needs MIGRATION_TEST_SERVER, like test_migrations.py.
"""
import os
import uuid
from datetime import datetime

import pytest

if not os.getenv("MIGRATION_TEST_SERVER"):
    pytest.skip("MIGRATION_TEST_SERVER is not set", allow_module_level=True)

from fastapi import HTTPException  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402
from sqlalchemy.pool import NullPool  # noqa: E402
from sqlmodel import Session  # noqa: E402

from app import models as m  # noqa: E402
from app.api.v1 import grading_checks as api  # noqa: E402
from app.api.v1.candidate_assessment import _background_grade_session  # noqa: E402
from app.core.config import settings  # noqa: E402
from app.db import migrations  # noqa: E402
from app.integrations import llm  # noqa: E402
from app.services import results  # noqa: E402
from app.services.grading import interview, store  # noqa: E402
from tests.migrations.test_migrations import database  # noqa: E402,F401

QUESTION = "How do you speed up a slow page?"
ANSWER = "I add an index and cache reads."
CHECKS = [{"text": t, "weight": 1} for t in ("index", "cache", "reads", "add")]


class User:
    def __init__(self, organization_id, user_id):
        self.organization_id, self.id = organization_id, user_id


def seed(engine):
    ids = {k: uuid.uuid4() for k in ("org", "other", "user", "group", "stage", "app", "assessment", "session", "question")}
    with engine.begin() as c:
        # only the columns grading reads; foreign keys are off for the rest
        c.execute(text("SET session_replication_role = replica"))

        def insert(table, **values):
            required = c.execute(
                text(
                    "SELECT column_name, data_type FROM information_schema.columns WHERE table_name = :t "
                    "AND is_nullable = 'NO' AND column_default IS NULL"
                ),
                {"t": table},
            ).all()
            blank = {"uuid": uuid.uuid4(), "integer": 0, "boolean": False, "numeric": 0, "jsonb": "{}"}
            for name, kind in required:
                if name not in values:
                    values[name] = blank.get(kind, datetime.utcnow() if "timestamp" in kind else "x")
            names = ", ".join(values)
            c.execute(text(f"INSERT INTO {table} ({names}) VALUES ({', '.join(':' + n for n in values)})"), values)

        insert("organizations", organization_id=ids["org"], organization_name="a", admin_email="a@x.test")
        insert("organizations", organization_id=ids["other"], organization_name="b", admin_email="b@x.test")
        insert("organization_users", user_id=ids["user"], organization_id=ids["org"],
               first_name="Mona", last_name="Adel")
        candidate = uuid.uuid4()
        insert("candidate_groups", group_id=ids["group"], organization_id=ids["org"])
        insert("github_analysis", candidate_id=candidate, organization_id=ids["org"],
               analysis_data='{"synthesis": {"questions": [{"question": "Why did you pick a queue?"}]}}')
        insert("candidate_applications", application_id=ids["app"], organization_id=ids["org"], group_id=ids["group"],
               candidate_id=candidate)
        insert("group_pipeline_stages", stage_id=ids["stage"], group_id=ids["group"], stage_type="assessment",
               organization_id=ids["org"], config_id=ids["assessment"],
               acceptance_criteria='{"github_questions_count": 3}')
        insert("assessments", assessment_id=ids["assessment"], passing_score=60)
        insert("ongoing_assessments", session_id=ids["session"], application_id=ids["app"],
               assessment_id=ids["assessment"], status="completed", max_points=10)
        insert("candidate_pipeline_progress", application_id=ids["app"], stage_id=ids["stage"], status="completed")
        insert("candidate_assigned_questions", assignment_id=ids["question"], session_id=ids["session"],
               question_snapshot='{"question_type": "essay", "question_text": "%s"}' % QUESTION)
        insert("candidate_answers", session_id=ids["session"], assignment_id=ids["question"],
               answer_data='{"text": "%s"}' % ANSWER, points_max=10)
    return ids


@pytest.mark.asyncio
async def test_essay_waits_for_approved_checks_then_scores(database, monkeypatch):  # noqa: F811
    migrations.upgrade()
    ids = seed(database)

    async def complete(task, messages, **kwargs):
        verdicts = [{"id": str(i), "verdict": "met", "quote": "add an index"} for i in range(1, 5)]
        return {"data": {"checks": verdicts}, "provider": "fake", "model": task}

    monkeypatch.setattr(llm, "complete", complete)
    engine = create_async_engine(settings.DATABASE_URL, poolclass=NullPool)
    sessions = lambda: AsyncSession(engine, expire_on_commit=False)  # noqa: E731
    monkeypatch.setattr("app.api.v1.candidate_assessment.async_session_factory", sessions)

    def scores():
        with database.connect() as c:
            return tuple(
                c.execute(text(f"SELECT {column} FROM {table}")).scalar()
                for table, column in [
                    ("candidate_answers", "points_earned"),
                    ("candidate_pipeline_progress", "score"),
                ]
            )

    def stage():
        with database.connect() as c:
            status, meta = c.execute(
                text("SELECT grading_status, grading_meta FROM candidate_pipeline_progress")
            ).one()
        return status, meta.get("review_reason"), meta.get("language")

    await _background_grade_session(ids["session"])
    assert scores() == (None, None)
    assert stage() == ("needs_review", "checks_not_approved", "en")

    author, stranger = User(ids["org"], ids["user"]), User(ids["other"], None)
    async with sessions() as session:
        request = api.GenerateChecksRequest(question_text=QUESTION, checks=CHECKS)
        draft = await api.generate_checks(request, author, session)
        with pytest.raises(HTTPException) as denied:
            await api.approve_checks(draft["check_set_id"], api.ApproveChecksRequest(), stranger, session)
        assert denied.value.status_code == 404
        assert await api.list_checks(stranger, session, QUESTION) == []
        approved = await api.approve_checks(draft["check_set_id"], api.ApproveChecksRequest(), author, session)
        assert (approved["status"], approved["version"]) == ("approved", 1)
        assert approved["approved_by_name"] == "Mona Adel"
        assert (await api.list_checks(author, session, QUESTION))[0]["approved_by_name"] == "Mona Adel"

        # an edit is a new draft, the approved version keeps grading until it is approved
        edit = api.GenerateChecksRequest(question_text=QUESTION, checks=[{**c, "weight": 2} for c in CHECKS])
        newer = await api.generate_checks(edit, author, session)
        assert (newer["status"], newer["version"], newer["approved_by_name"]) == ("draft", 2, None)
        assert (await store.approved_checks(session, ids["org"], QUESTION)).version == 1

        asked = api.StatusRequest(question_texts=[QUESTION, "never seen"])
        first, second = await api.check_status(asked, author, session)
        assert (first["status"], first["version"], first["approved_by_name"]) == ("approved", 1, "Mona Adel")
        assert first["draft_check_set_id"] == newer["check_set_id"]
        assert (second["status"], second["check_set_id"]) == (None, None)
        assert (await api.check_status(asked, stranger, session))[0]["status"] is None

        by_stage = api.StatusRequest(stage_id=ids["stage"])
        rows = await api.check_status(by_stage, author, session)
        assert {(r["question_text"], r["source"], r["status"]) for r in rows} == {
            (QUESTION, "bank", "approved"),
            ("Why did you pick a queue?", "github", None),
        }
        with pytest.raises(HTTPException) as hidden:
            await api.check_status(by_stage, stranger, session)
        assert hidden.value.status_code == 404

    await _background_grade_session(ids["session"])
    assert [float(v) for v in scores()] == [10, 100]
    assert stage() == ("graded", None, "en")

    # the same approved set grades a transcript of this question
    with database.begin() as c:
        c.execute(text("SET session_replication_role = replica"))
        interview_id, response_id = uuid.uuid4(), uuid.uuid4()
        c.execute(
            text(
                "INSERT INTO ongoing_interviews (session_id, config_id, application_id, organization_id, "
                "interview_type, status, flag_count) VALUES (:s, :s, :a, :o, 'recorded', 'completed', 0)"
            ),
            {"s": interview_id, "a": ids["app"], "o": ids["org"]},
        )
        c.execute(
            text(
                "INSERT INTO interview_responses (response_id, session_id, question_id, question_order, "
                "question_text, retake_number, processing_status) VALUES (:r, :s, 'q1', 1, :q, 1, 'processing')"
            ),
            {"r": response_id, "s": interview_id, "q": QUESTION},
        )
    raw = database.raw_connection()
    try:
        result = await __import__("asyncio").to_thread(
            interview.grade_transcript, raw.cursor(), str(response_id), QUESTION, ANSWER
        )
    finally:
        raw.close()
    assert (result.status, result.score, result.check_version) == ("graded", 100, 1)

    raw = database.raw_connection()
    try:
        unclear = await __import__("asyncio").to_thread(
            interview.grade_transcript, raw.cursor(), str(response_id), QUESTION, ANSWER, 0.2
        )
    finally:
        raw.close()
    assert (unclear.status, unclear.score, unclear.reason) == ("needs_review", None, "low_transcript_quality")

    # the stage is totalled once every answer is processed
    with database.begin() as c:
        c.execute(text("SET session_replication_role = replica"))
        c.execute(
            text("UPDATE group_pipeline_stages SET stage_type = 'ai_interview' WHERE stage_id = :s"),
            {"s": ids["stage"]},
        )
        c.execute(
            text("UPDATE interview_responses SET processing_status = 'completed', ai_score = 75, ai_feedback = '{}'")
        )
    async with sessions() as session:
        assert await results.record_interview(session, interview_id) == "graded"
        await session.commit()
    assert scores()[1] == 75

    # an answer that waits for a person is not a failure, and says why
    with database.begin() as c:
        waiting = '{"grading": {"status": "needs_review", "reason": "checks_not_approved", "language": "ar"}}'
        c.execute(text("UPDATE interview_responses SET ai_score = NULL, ai_feedback = CAST(:f AS jsonb)"), {"f": waiting})
    async with sessions() as session:
        assert await results.record_interview(session, interview_id) == "needs_review"
        await session.commit()
    assert stage() == ("needs_review", "checks_not_approved", "ar")
    assert scores()[1] is None
