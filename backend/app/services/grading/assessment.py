"""essay grading for written assessments, and reporting the session outcome."""
from sqlalchemy import text

from app.services.grading.engine import GradeResult, grade, language_of, overall_language, stage_reason
from app.services.grading.record import record_grading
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
        return 0.0, {"ai_score": 0.0, "ai_feedback": "No answer was written.", "grading": result.as_dict()}, result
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

    fields = {"grading": result.as_dict()}
    if result.status == "graded":
        met = sum(c["verdict"] == "met" for c in result.checks)
        fields["ai_score"] = round(result.score / 100, 3)
        fields["ai_feedback"] = f"{met} of {len(result.checks)} checks met."
        return round(result.score / 100 * points_max, 2), fields, result
    reason = result.error or f"graders disagree, possible score {result.low}-{result.high}%"
    fields["ai_feedback"] = f"Needs review: {reason}."
    return None, fields, result


async def pending_answers(session, session_id) -> int:
    query = text("SELECT COUNT(*) FROM candidate_answers WHERE session_id = :session_id AND points_earned IS NULL")
    return (await session.execute(query, {"session_id": session_id})).scalar() or 0


async def report(session, session_id, results: list, score: float | None = None) -> str:
    """send the session outcome to the results service. score is ignored unless graded."""
    rows = (
        await session.execute(
            text("""
                SELECT oa.application_id, gps.stage_id
                FROM ongoing_assessments oa
                JOIN candidate_applications ca ON ca.application_id = oa.application_id
                JOIN group_pipeline_stages gps
                  ON gps.group_id = ca.group_id AND gps.config_id = oa.assessment_id
                 AND gps.stage_type = 'assessment'
                WHERE oa.session_id = :session_id
            """),
            {"session_id": session_id},
        )
    ).all()
    failed = [r for r in results if r.status == "grading_failed"]
    if failed:
        status = "grading_failed"
    else:
        status = "needs_review" if await pending_answers(session, session_id) else "graded"
    meta = {
        "model": ", ".join(sorted({m for r in results for m in r.models})),
        "prompt_version": results[0].prompt_version if results else None,
        "checks": [r.meta() for r in results],
        "language": overall_language(r.language for r in results),
    }
    if status == "needs_review":
        meta["review_reason"] = stage_reason(r.reason for r in results)
    for application_id, stage_id in rows:
        await record_grading(
            application_id,
            stage_id,
            status,
            score=score if status == "graded" else None,
            error=failed[0].error if failed else None,
            meta=meta,
            session=session,
        )
    return status
