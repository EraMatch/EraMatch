"""Live interview math: 1 is 0, 2 is 50, 3 is 100, without rounding on the way."""
from decimal import Decimal

import pytest

from app.services.live_interview.judge import (
    _auto_verdict,
    _phase_c_score_with_questions,
    _read_score,
    _unasked,
)

DIMENSIONS = [
    {"dimension_id": "d1", "name": "Depth", "weight": 0.5},
    {"dimension_id": "d2", "name": "Testing", "weight": 0.5},
]


def asked(*scores, dimension="d1"):
    return [{"dimension_id": dimension, "question_score": s} for s in scores]


@pytest.mark.parametrize("scores, percent", [((2.4,), 70), ((2.5,), 75), ((1,), 0), ((3,), 100), ((2, 3, 2), "66.67")])
def test_average_is_not_rounded(scores, percent):
    _, overall, _, _ = _phase_c_score_with_questions(asked(*scores), DIMENSIONS)
    assert overall * 100 == Decimal(percent)


def test_unasked_topics_do_not_lower_the_score():
    pct, _, _, found = _phase_c_score_with_questions(asked(3), DIMENSIONS)
    assert pct == 100
    assert list(found) == ["d1"]
    assert _unasked(found, DIMENSIONS) == ["Testing"]


def test_nothing_asked_has_no_score():
    pct, overall, _, found = _phase_c_score_with_questions([], DIMENSIONS)
    assert (pct, overall, found) == (None, None, {})


@pytest.mark.parametrize("value", [None, "", "good", 0, 4, float("nan")])
def test_a_bad_rating_is_a_failure(value):
    with pytest.raises((TypeError, ValueError)):
        _read_score(value)


@pytest.mark.parametrize("score, mark, label", [(50, 50, "pass"), (49, 50, "borderline"), (20, 50, "fail"), (85, 90, "borderline")])
def test_the_label_agrees_with_the_pass_mark(score, mark, label):
    assert _auto_verdict(score, mark) == label
