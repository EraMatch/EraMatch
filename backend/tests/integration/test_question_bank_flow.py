"""bank flow against a real postgres with a stubbed ai.

set TEST_DATABASE_URL to a migrated throwaway database,
for example postgresql://test@127.0.0.1:55432/em_bank
"""
import os
from uuid import uuid4

import pytest
import pytest_asyncio
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import create_async_engine
from sqlmodel import Session, create_engine, select
from sqlmodel.ext.asyncio.session import AsyncSession

URL = os.getenv("TEST_DATABASE_URL")
if not URL:
    pytest.skip("TEST_DATABASE_URL is not set", allow_module_level=True)

from app.models import (  # noqa: E402
    Organization,
    OrganizationUser,
    Position,
    Project,
    QuestionBank,
    QuestionBankVersion,
    QuestionImportJob,
)
from app.schemas.questions import QuestionBankCreateRequest  # noqa: E402
from app.services import question_ai  # noqa: E402
from app.services.assessments import _require_approved  # noqa: E402
from app.services.questions import QuestionService  # noqa: E402
from worker.tasks.question_import import _run_plan  # noqa: E402

engine = create_engine(URL)


def mcq_payload(text, answer=0):
    return QuestionBankCreateRequest(text=text, type="Multiple Choice", options=["yes", "no"], correctAnswer=answer)


@pytest.fixture
def org():
    with Session(engine, expire_on_commit=False) as session:
        organization = Organization(organization_name="t", admin_email=f"{uuid4()}@x.test", admin_password_hash="x")
        session.add(organization)
        session.flush()
        user = OrganizationUser(
            organization_id=organization.id, email=f"{uuid4()}@x.test", password_hash="x",
            first_name="a", last_name="b", role="Technical",
        )
        session.add(user)
        session.flush()
        project = Project(organization_id=organization.id, name="p")
        session.add(project)
        session.flush()
        position = Position(
            project_id=project.id, organization_id=organization.id, job_title="dev", required_skills=["python"]
        )
        session.add(position)
        session.commit()
        return user, position


@pytest_asyncio.fixture
async def service(org):
    async_engine = create_async_engine(URL.replace("postgresql://", "postgresql+asyncpg://"))
    async with AsyncSession(async_engine, expire_on_commit=False) as session:
        yield QuestionService(session, org[0])
    await async_engine.dispose()


@pytest.mark.asyncio
async def test_editing_updates_the_same_question_and_keeps_a_version(service):
    text = f"is {uuid4()} a uuid"
    created = await service.create_question(mcq_payload(text))
    assert created.status == "approved"

    edited = await service.update_question(created.id, mcq_payload(text, answer=1))
    assert (edited.id, edited.version, edited.correctAnswer) == (created.id, 2, 1)
    assert [q.id for q in await service.get_question_bank()] == [created.id]
    old = (await service.session.exec(select(QuestionBankVersion).where(QuestionBankVersion.question_id == created.id))).one()
    assert old.snapshot["correct_answer"] == {"answer": 0}


@pytest.mark.asyncio
async def test_a_blocked_question_cannot_be_approved_or_used(service):
    bad = await service.create_question(mcq_payload("pick one", answer=None))
    assert bad.status == "draft" and bad.warnings
    with pytest.raises(HTTPException) as refused:
        await service.approve_question(bad.id)
    assert refused.value.status_code == 422
    stored = await service.session.get(QuestionBank, bad.id)
    with pytest.raises(HTTPException):
        _require_approved(stored)

    await service.update_question(bad.id, mcq_payload("pick one", answer=0))
    assert (await service.approve_question(bad.id)).status == "approved"


@pytest.mark.asyncio
async def test_other_organizations_cannot_touch_a_question(service):
    created = await service.create_question(mcq_payload("mine"))
    service.org_id = uuid4()
    for call in (service.approve_question(created.id), service.update_question(created.id, mcq_payload("x"))):
        with pytest.raises(Exception, match="not found"):
            await call


def test_plan_generation_keeps_drafts_and_reports_failures(org, monkeypatch):
    user, position = org
    replies = [{"text": "what does len return", "options": ["size", "type"], "correct_answer": 0}, None]

    def generate(payload, organization_id):
        reply = replies.pop(0)
        if reply is None:
            raise question_ai.QuestionAIError("model timed out")
        return reply

    monkeypatch.setattr(question_ai, "generate_one", generate)
    monkeypatch.setattr(question_ai, "critique", lambda *args: ["wording is vague"])
    cell = {"skill": "python", "level": "Easy", "type": "mcq", "language": "English"}
    with Session(engine) as session:
        job = QuestionImportJob(
            organization_id=user.organization_id, created_by_user_id=user.id, import_type="plan",
            draft_questions=[{"cell": cell, "status": "pending"}, {"cell": cell, "status": "pending"}],
        )
        session.add(job)
        session.commit()
        _run_plan(session, job, session.get(Position, position.id))

        first, second = job.draft_questions
        assert first["status"] == "ok" and second == {"cell": cell, "status": "failed", "error": "model timed out"}
        assert job.total_generated == 1 and "1 of 2" in job.error_message
        question = session.get(QuestionBank, first["question_id"])
        assert question.status == "draft"
        assert [w["message"] for w in question.checks] == ["wording is vague"]
