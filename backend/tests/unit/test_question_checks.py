from types import SimpleNamespace

import pytest

from app.services import code_runner, question_ai, question_generation
from app.services.question_checks import blocking, check_question, correct_indices, normalize_cases


def codes(issues):
    return {i["code"] for i in issues}


def mcq(options, answer):
    return check_question("mcq", "what is a heap", {"options": options}, {"answer": answer} if answer is not None else None)


@pytest.mark.parametrize("answer", [None, [0, 1], 7])
def test_mcq_needs_exactly_one_correct_option(answer):
    assert "correct_answer" in codes(blocking(mcq(["a", "b"], answer)))


def test_mcq_give_aways_warn_but_do_not_block():
    found = mcq(["a tree shaped structure that keeps the smallest item on top", "a list", "All of the above"], 0)
    assert codes(found) == {"give_away"} and not blocking(found)


def test_near_duplicate_is_flagged():
    found = check_question("mcq", "What is a heap?", {"options": ["a", "b"]}, {"answer": 0}, ["what is a  HEAP"])
    assert "duplicate" in codes(found)


def test_essay_needs_yes_no_checks():
    assert "rubric" in codes(blocking(check_question("essay", "explain caching", {}, None)))
    checks = [{"check": f"Mentions point {i}?"} for i in range(4)]
    assert check_question("essay", "explain caching", {"rubric_yes_no_checks": checks}, None) == []


CODING = {"language": "python", "test_cases": [{"input": "[1,2]", "expectedOutput": "3"}]}
SOLUTION = {"reference_solution": "def f(a): return sum(a)"}


def coding(monkeypatch, result):
    seen = []
    monkeypatch.setattr(code_runner, "run", lambda *args, **kwargs: seen.append((args, kwargs)) or result)
    return blocking(check_question("coding", "sum a list", CODING, SOLUTION)), seen


def outputs(*values, status="ok"):
    return code_runner.RunResult("ok", [code_runner.CaseOutput(status, v) for v in values])


def test_coding_without_runner_is_not_verified(monkeypatch):
    assert codes(coding(monkeypatch, code_runner.RunResult("sandbox_error"))[0]) == {"not_verified"}


def test_coding_reference_must_pass_its_tests(monkeypatch):
    assert coding(monkeypatch, outputs("3"))[0] == []
    assert codes(coding(monkeypatch, outputs("4"))[0]) == {"reference_failed"}
    assert codes(coding(monkeypatch, outputs("", status="timeout"))[0]) == {"reference_failed"}


def test_expected_values_never_go_to_the_runner(monkeypatch):
    _, seen = coding(monkeypatch, outputs("3"))
    args, kwargs = seen[0]
    assert args[2] == ["[1,2]"] and kwargs["function_name"] == "f"


def test_editor_test_cases_reach_the_judge_shape():
    assert normalize_cases([{"input": "1", "expectedOutput": "2", "isHidden": True}]) == [
        {"input": "1", "expected": "2", "is_hidden": True}
    ]


def test_every_stored_answer_format_is_read():
    for stored in ({"answer": 2}, {"correct_index": 2}, {"correct_option": "c"}):
        assert correct_indices(stored) == [2]


def test_plan_stays_inside_the_limit():
    cells = question_generation.build_plan(
        [f"skill{i}" for i in range(12)], ["mcq", "essay", "code"], ["Easy", "Medium", "Hard"], "English", "python"
    )
    assert sum(c["count"] for c in cells) == question_generation.MAX_QUESTIONS
    assert {c["language"] for c in cells if c["type"] == "coding"} == {"python"}


def test_critic_outage_is_a_visible_warning(monkeypatch):
    def down(*args):
        raise question_ai.QuestionAIError("down")

    monkeypatch.setattr(question_ai, "critique", down)
    row = {"question_type": "mcq", "question_text": "q", "question_config": {"options": ["a", "b"]}, "correct_answer": {"answer": 0}}
    assert codes(question_generation.review(row, [], "org")) == {"critic_unavailable"}
