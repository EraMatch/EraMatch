"""
Essay grading through the real chain: backend client, ai service, fake models.

Whatever goes wrong there is no score, a person is told why, and a retry works.
"""
from uuid import uuid4

import pytest

from app.models import CandidateAssignedQuestion, OngoingAssessment, QuestionBank
from app.services import results

pytestmark = pytest.mark.asyncio

QUESTION = "Your API returns duplicate rows after a new join. How do you find out why?"


def verdicts(quote: str, met: int = 3) -> dict:
    return {"checks": [
        {"id": str(i), "verdict": "met" if i <= met else "not_met", "quote": quote if i <= met else ""}
        for i in range(1, 6)
    ]}


class Exam:
    """A candidate with one right multiple choice answer and one essay, sent from the portal."""

    def __init__(self, portal):
        self.portal, self.world = portal, portal.world
        self.quote = f"compare the row counts {uuid4().hex}"
        self.essay = f"I would {self.quote} before and after the join."

    async def approve_checks(self):
        draft = await self.portal.call(
            "tech", "post", "/recruiter/grading/checks/generate", expect=201,
            json={"question_text": QUESTION, "checks": [{"text": f"check {i}", "weight": 1} for i in range(1, 6)]},
        )
        await self.portal.call(
            "hr", "post", f"/recruiter/grading/checks/{draft.json()['check_set_id']}/approve", json={}
        )

    async def sit(self):
        w = self.world
        self.person = await w.person()
        self.candidate = await self.portal.candidate(self.person)
        attempt = await w.add(
            OngoingAssessment(
                assessment_id=w.assessment.id, application_id=self.person.id, organization_id=w.org.id,
                assigned_questions={}, status="in_progress", started_at=results.now(), max_points=20,
            )
        )
        answers = []
        for order, (kind, text, correct, answer) in enumerate(
            (
                ("mcq", "Which join keeps every left row?", {"correct_index": 1}, {"selected_option": 1}),
                ("essay", QUESTION, {}, {"text": self.essay}),
            ),
            start=1,
        ):
            question = await w.add(
                QuestionBank(organization_id=w.org.id, question_type=kind, question_text=text,
                             question_config={}, correct_answer=correct, points=10)
            )
            await w.add(
                CandidateAssignedQuestion(
                    session_id=attempt.id, section_id=uuid4(), display_order=order,
                    question_snapshot={"question_id": str(question.id), "question_type": kind,
                                       "question_text": text, "correct_answer": correct, "points": 10},
                )
            )
            answers.append((str(question.id), answer))
        await results.mark_started(w.db, self.person.id, w.stages["assessment"].stage_id, attempt.id, "assessment")
        await w.db.commit()
        for question_id, answer in answers:
            await self.portal.call(
                self.candidate, "post", "/assessment/answer",
                json={"session_id": str(attempt.id), "question_id": question_id, "answer_data": answer},
            )
        await self.portal.call(self.candidate, "post", "/assessment/submit", json={"session_id": str(attempt.id)})
        return self

    async def result(self) -> dict:
        rows = (await self.portal.call("hr", "get", f"{self.portal.results}?stage=assessment")).json()["items"]
        return next(r for r in rows if r["application_id"] == str(self.person.id))

    def body(self, **extra) -> dict:
        return {"stage": "assessment", "application_ids": [str(self.person.id)], **extra}

    async def retry(self):
        await self.portal.call("hr", "post", f"{self.portal.results}/retry", json=self.body())
        return await self.result()

    async def assert_no_score(self, status: str):
        item = await self.result()
        assert item["grading_status"] == status, item
        assert (item["ai_score"], item["effective_score"], item["verdict"]) == (None, None, "not_graded")
        assert item["grading_error"]
        p = await self.world.progress(self.person)
        assert (p.score, p.passed, p.decision) == (None, None, "undecided")
        refused = await self.portal.call(
            "hr", "post", f"{self.portal.results}/decisions", expect=422,
            json=self.body(decision="advanced", reason="looks fine"),
        )
        assert refused.json()["detail"]["code"] == "no_score"
        return item


def both_say(ai, reply: dict):
    ai.set_reply("grading_a", reply)
    ai.set_reply("grading_b", reply)


async def test_two_graders_agree_and_the_code_does_the_sum(portal, ai):
    exam = Exam(portal)
    await exam.approve_checks()
    both_say(ai, verdicts(exam.quote))
    await exam.sit()
    item = await exam.result()
    # 10 of 10 for the choice and 6 of 10 for the essay
    assert (item["grading_status"], item["ai_score"], item["verdict"]) == ("graded", 80, "meets")
    assert sorted((c["task"], c["model"]) for c in ai.calls) == [("grading_a", "model-a"), ("grading_b", "model-b")]


async def test_when_the_first_provider_is_down_the_second_one_grades(portal, ai):
    exam = Exam(portal)
    await exam.approve_checks()
    both_say(ai, verdicts(exam.quote))
    ai.set_mode("rate_limit", task="grading_a", times=3)
    await exam.sit()
    assert (await exam.result())["ai_score"] == 80
    used = [c["path"] for c in ai.calls if c["task"] == "grading_a"]
    assert used == ["/v1/chat/completions"] * 3 + ["/api/chat"]


@pytest.mark.parametrize("mode", ["rate_limit", "invalid_json", "cut_off", "timeout"])
async def test_a_broken_model_gives_no_score_and_a_retry_works(portal, ai, mode):
    exam = Exam(portal)
    await exam.approve_checks()
    both_say(ai, verdicts(exam.quote))
    ai.set_mode(mode, task="grading_b")
    await exam.sit()
    await exam.assert_no_score("grading_failed")

    ai.set_mode("ok", task="grading_b")
    item = await exam.retry()
    assert (item["grading_status"], item["ai_score"], item["grading_error"]) == ("graded", 80, None)


@pytest.mark.parametrize("fault, reason", [("disagree", "graders_disagree"), ("quote", "quote_not_found")])
async def test_an_unsure_answer_waits_for_a_person(portal, ai, fault, reason):
    exam = Exam(portal)
    await exam.approve_checks()
    both_say(ai, verdicts(exam.quote))
    if fault == "disagree":
        ai.set_reply("grading_b", verdicts(exam.quote, met=1))
    else:
        ai.set_mode("wrong_quote")
    await exam.sit()
    item = await exam.assert_no_score("needs_review")
    assert item["review_reason"] == reason

    scored = await portal.call(
        "tech", "post", f"{portal.results}/score",
        json={"stage": "assessment", "application_id": str(exam.person.id), "score": 75, "reason": "read it"},
    )
    assert scored.json()["items"][0]["effective_score"] == 75
    assert scored.json()["items"][0]["ai_score"] is None


async def test_unapproved_checks_are_never_graded_until_approved(portal, ai):
    exam = Exam(portal)
    both_say(ai, verdicts(exam.quote))
    await exam.sit()
    item = await exam.assert_no_score("needs_review")
    assert item["review_reason"] == "checks_not_approved"
    assert not ai.calls

    await exam.approve_checks()
    item = await exam.retry()
    assert (item["grading_status"], item["ai_score"]) == ("graded", 80)


async def test_drafting_checks_with_a_broken_model_saves_nothing(portal, ai):
    ask = {"question_text": QUESTION}
    path = "/recruiter/grading/checks"
    ai.set_mode("rate_limit")
    await portal.call("tech", "post", f"{path}/generate", expect=503, json=ask)
    ai.set_mode("invalid_json")
    await portal.call("tech", "post", f"{path}/generate", expect=502, json=ask)
    assert (await portal.call("tech", "get", path, params=ask)).json() == []
