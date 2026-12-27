"""essay grading for written assessments. app/services/results.py totals the session."""
from sqlalchemy import text

from app.services.grading.engine import GradeResult, grade, language_of
from app.services.grading.store import approved_checks


async def load_checks(session, session_id, question_texts) -> tuple:
    """(organization_id, {question text: approved set or None})."""
    organization_id = (
        await session.execute(
            text("""
                SELECT ca.organization_id
                FROM ongoing_assessments oa
                JOIN candidate_applications ca ON ca.application_id = oa.application_id
                WHERE oa.session_id = :session_id
            """),
            {"session_id": session_id},
        )
    ).scalar()
    sets = {q: await approved_checks(session, organization_id, q) for q in set(question_texts)}
    # plain values, so nothing reloads after the caller commits
    return organization_id, {q: (s.checks, s.version) if s else None for q, s in sets.items()}


async def grade_essay(question, answer, check_set, organization_id, points_max):
    """returns (points or None, fields for answer_data, result)."""
    if not (answer or "").strip():
        # nothing was written: that is the candidate's answer, not a failure
        result = GradeResult("graded", score=0.0)
        return 0.0, {"grading_status": "graded", "grading_error": None, "ai_score": 0.0, "ai_feedback": "No answer was written.", "grading": result.as_dict()}, result
    if check_set is None:
        result = GradeResult(
            "needs_review",
            error="no approved checks for this question",
            language=language_of(answer),
            reason="checks_not_approved",
        )
    else:
        checks, version = check_set
        result = await grade(question, answer, checks, organization_id, version)

    fields = {"grading": result.as_dict(), "grading_status": result.status, "grading_error": result.error}
    if result.status == "graded":
        met = sum(c["verdict"] == "met" for c in result.checks)
        fields["ai_score"] = round(result.score / 100, 3)
        fields["ai_feedback"] = f"{met} of {len(result.checks)} checks met."
        return round(result.score / 100 * points_max, 2), fields, result
    reason = result.error or f"graders disagree, possible score {result.low}-{result.high}%"
    fields["ai_feedback"] = f"Needs review: {reason}."
    return None, fields, result
