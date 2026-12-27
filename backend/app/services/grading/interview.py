"""transcript grading for recorded interview answers (sync, used by the video worker)."""
import asyncio

from app.services.grading import store
from app.services.grading.engine import (
    MIN_TRANSCRIPT_CONFIDENCE,
    GradeResult,
    grade,
    language_of,
    overall_language,
    stage_reason,
)
from app.services.grading.record import record_grading


def organization_of(cursor, response_id: str):
    cursor.execute(
        """
        SELECT oi.organization_id FROM interview_responses ir
        JOIN ongoing_interviews oi ON oi.session_id = ir.session_id
        WHERE ir.response_id = %s
        """,
        (response_id,),
    )
    row = cursor.fetchone()
    return str(row[0]) if row else None


def grade_transcript(
    cursor, response_id: str, question: str, transcript: str, confidence: float | None = None
) -> GradeResult:
    organization_id = organization_of(cursor, response_id)
    cursor.execute(
        """
        SELECT checks, version FROM grading_check_sets
        WHERE organization_id = %s AND question_hash = %s AND status = 'approved'
        ORDER BY version DESC LIMIT 1
        """,
        (organization_id, store.question_hash(question)),
    )
    approved = cursor.fetchone()
    if not approved:
        return GradeResult(
            "needs_review",
            error="no approved checks for this question",
            language=language_of(transcript),
            reason="checks_not_approved",
        )
    # not every engine reports confidence
    if confidence is not None and confidence < MIN_TRANSCRIPT_CONFIDENCE:
        return GradeResult(
            "needs_review",
            error="transcript quality too low to grade",
            language=language_of(transcript),
            check_version=approved[1],
            reason="low_transcript_quality",
        )
    return asyncio.run(grade(question, transcript, approved[0], organization_id, approved[1]))


def answer_feedback(result: GradeResult) -> dict:
    """ai_feedback in the shape the profile page reads, resolved checks only."""
    total = sum(c["weight"] for c in result.checks)
    resolved = [c for c in result.checks if c["verdict"] != "unresolved"]
    if result.status == "graded":
        summary = f"{sum(c['verdict'] == 'met' for c in resolved)} of {len(result.checks)} checks met."
    else:
        reason = result.error or f"graders disagree, possible score {result.low}-{result.high}%"
        summary = f"Needs review: {reason}."
    return {
        "feedback": summary,
        "criteria_scores": [
            {
                "check": c["text"],
                "weight": round(c["weight"] / total, 3),
                "score_1_5": 5 if c["verdict"] == "met" else 1,
                "cited_quote": c["a"]["quote"],
                "reasoning": "both graders agreed",
            }
            for c in resolved
        ],
        "grading": result.as_dict(),
    }


def report_session(cursor, session_id) -> None:
    """once every answer is processed, tell the results service how the stage went."""
    cursor.execute(
        """
        SELECT ir.processing_status, ir.ai_score, ir.ai_feedback
        FROM interview_responses ir
        WHERE ir.session_id = %s AND ir.processing_status <> 'cancelled'
        """,
        (session_id,),
    )
    rows = cursor.fetchall()
    if not rows or any(status not in ("completed", "failed") for status, _, _ in rows):
        return
    failed = [f for status, _, f in rows if status == "failed" or (f or {}).get("grading", {}).get("status") == "grading_failed"]
    scores = [float(score) for _, score, _ in rows if score is not None]
    if failed:
        status = "grading_failed"
    else:
        status = "graded" if len(scores) == len(rows) else "needs_review"
    gradings = [(f or {}).get("grading") or {} for _, _, f in rows]
    meta = {
        "model": ", ".join(sorted({m for g in gradings for m in g.get("models", [])})),
        "prompt_version": next((g["prompt_version"] for g in gradings if g.get("prompt_version")), None),
        "checks": [g.get("checks", []) for g in gradings],
        "language": overall_language(g.get("language") for g in gradings),
    }
    if status == "needs_review":
        meta["review_reason"] = stage_reason(g.get("reason") for g in gradings)
    cursor.execute(
        """
        SELECT oi.application_id, gps.stage_id
        FROM ongoing_interviews oi
        JOIN candidate_applications ca ON ca.application_id = oi.application_id
        JOIN group_pipeline_stages gps ON gps.group_id = ca.group_id AND gps.stage_type = 'ai_interview'
        WHERE oi.session_id = %s
        """,
        (session_id,),
    )
    for application_id, stage_id in cursor.fetchall():
        asyncio.run(
            record_grading(
                application_id,
                stage_id,
                status,
                score=round(sum(scores) / len(scores), 1) if status == "graded" else None,
                error=(failed[0] or {}).get("error") if failed else None,
                meta=meta,
            )
        )
