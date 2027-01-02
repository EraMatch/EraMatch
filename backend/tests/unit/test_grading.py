"""checklist grading: the sum, the quotes, disagreement and failure."""
import pytest

from app.integrations import llm
from app.services.grading import engine
from app.services.grading.assessment import grade_essay

ANSWER = "I add an index, then cache reads in Redis. بنعمل caching عشان السرعة. I measure first."
CHECKS = engine.validate_checks(
    [{"text": t, "weight": w} for t, w in [("index", 3), ("cache", 2), ("measure", 3), ("invalidation", 2)]]
)
QUOTES = {"1": "add an index", "2": "cache reads in Redis", "3": "I measure first"}


def says(verdicts, quotes=QUOTES):
    return [{"id": i, "verdict": v, "quote": quotes.get(i, "") if v == "met" else ""} for i, v in verdicts.items()]


def graders(monkeypatch, a, b, models=("alpha", "beta")):
    async def complete(task, messages, **kwargs):
        index = 0 if task == "grading_a" else 1
        return {"data": {"checks": (a, b)[index]}, "provider": "fake", "model": models[index]}

    monkeypatch.setattr(llm, "complete", complete)


AGREED = says({"1": "met", "2": "met", "3": "met", "4": "not_met"})


@pytest.mark.asyncio
async def test_worked_example_split_then_person_gives_80(monkeypatch):
    graders(monkeypatch, AGREED, says({"1": "met", "2": "met", "3": "not_met", "4": "not_met"}))
    result = await engine.grade("q", ANSWER, CHECKS)
    assert (result.status, result.score, result.low, result.high) == ("needs_review", None, 50, 80)
    assert result.reason == "graders_disagree"
    decided = engine.apply_person(result, {"3": "met"})
    assert (decided.status, decided.score) == ("graded", 80)


@pytest.mark.asyncio
async def test_agreement_gives_the_weighted_score(monkeypatch):
    graders(monkeypatch, AGREED, AGREED)
    result = await engine.grade("q", ANSWER, CHECKS)
    assert (result.status, result.score) == ("graded", 80)


@pytest.mark.asyncio
async def test_a_quote_missing_from_the_answer_is_never_accepted(monkeypatch):
    invented = says({"1": "met", "2": "met", "3": "met", "4": "met"}, {**QUOTES, "4": "I expire keys with a ttl"})
    graders(monkeypatch, invented, invented)
    result = await engine.grade("q", ANSWER, CHECKS)
    assert result.status == "needs_review" and result.score is None
    assert result.checks[3]["verdict"] == "unresolved"
    assert result.meta()["review_reason"] == "quote_not_found"


@pytest.mark.asyncio
async def test_same_model_twice_is_not_agreement(monkeypatch):
    graders(monkeypatch, AGREED, AGREED, models=("alpha", "alpha"))
    result = await engine.grade("q", ANSWER, CHECKS)
    assert result.status == "needs_review" and result.score is None
    assert result.reason == "graders_not_independent"


@pytest.mark.asyncio
async def test_a_refused_second_grader_leaves_it_to_a_person(monkeypatch):
    async def complete(*args, **kwargs):
        raise llm.AISameGrader("same model")

    monkeypatch.setattr(llm, "complete", complete)
    result = await engine.grade("q", ANSWER, CHECKS)
    assert (result.status, result.score) == ("needs_review", None)
    assert result.reason == "graders_not_independent"
    decided = engine.apply_person(result, {c["id"]: "met" for c in CHECKS})
    assert decided.score == 100


def test_a_stage_reports_its_most_urgent_reason():
    assert engine.stage_reason([None, "graders_disagree", "checks_not_approved"]) == "checks_not_approved"
    assert engine.stage_reason([None]) == "answers_pending"


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [llm.AIUnavailable, llm.AIInvalidOutput])
async def test_model_failure_is_not_a_score(monkeypatch, error):
    async def complete(*args, **kwargs):
        raise error("down")

    monkeypatch.setattr(llm, "complete", complete)
    points, fields, result = await grade_essay("q", ANSWER, (CHECKS, 1), None, 10)
    assert (points, result.status, result.score) == (None, "grading_failed", None)
    assert "ai_score" not in fields


@pytest.mark.asyncio
async def test_no_approved_checks_means_no_score():
    points, fields, result = await grade_essay("q", ANSWER, None, None, 10)
    assert (points, result.status) == (None, "needs_review")


@pytest.mark.parametrize(
    "answer,language",
    [("I add an index", "en"), ("بنعمل caching عشان السرعة", "mixed"), ("بنحسن سرعة الصفحة", "ar"), ("42", None)],
)
@pytest.mark.asyncio
async def test_result_carries_the_answer_language(monkeypatch, answer, language):
    graders(monkeypatch, AGREED, AGREED)
    result = await engine.grade("q", answer, CHECKS)
    assert result.meta()["language"] == language
    assert engine.apply_person(result, {}).language == language


def test_stage_language():
    assert engine.overall_language(["ar", None, "ar"]) == "ar"
    assert engine.overall_language(["ar", "en"]) == "mixed"
    assert engine.overall_language([None]) is None


@pytest.mark.parametrize("count", [3, 9])
def test_four_to_eight_checks(count):
    with pytest.raises(ValueError):
        engine.validate_checks([{"text": "x", "weight": 1}] * count)
