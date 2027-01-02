"""Candidates get outcomes, never grading: no candidate route may declare these fields."""
import pytest
from pydantic import TypeAdapter

from app.api import deps
from app.api.v1 import candidate_assessment, candidate_interview, candidate_portal, live_interview_v2, results

HIDDEN = {
    "score", "ai_score", "human_score", "effective_score", "total_score", "overall_score", "overall_score_pct",
    "percentage", "points_earned", "is_correct", "passed", "verdict", "auto_verdict", "meets_criteria",
    "feedback", "ai_feedback", "criteria_scores", "dimension_scores", "evaluation",
    "grading_meta", "grading_status", "grading_error", "review_reason", "decision_reason",
}


def _calls(dependant):
    yield dependant.call
    for child in dependant.dependencies:
        yield from _calls(child)


def candidate_routes():
    for module in (candidate_assessment, candidate_interview, candidate_portal, live_interview_v2, results):
        for route in module.router.routes:
            if deps.get_current_candidate in _calls(route.dependant):
                yield route


def _fields(schema):
    if isinstance(schema, dict):
        yield from schema.get("properties", {})
        for value in schema.values():
            yield from _fields(value)
    elif isinstance(schema, list):
        for value in schema:
            yield from _fields(value)


@pytest.mark.parametrize("route", [pytest.param(r, id=r.path) for r in candidate_routes()])
def test_no_grading_in_candidate_schemas(route):
    if route.response_model is None:
        return  # the untyped ones are called for real in tests/database
    assert not HIDDEN & set(_fields(TypeAdapter(route.response_model).json_schema()))


def test_the_routes_are_found():
    assert {"/assessment/submit", "/interview/status/{session_id}", "/candidate/outcomes"} <= {
        r.path for r in candidate_routes()
    }
