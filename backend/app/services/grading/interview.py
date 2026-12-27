"""transcript grading for recorded interview answers (sync, used by the video worker)."""
import asyncio

from app.services.grading import store
from app.services.grading.engine import (
    MIN_TRANSCRIPT_CONFIDENCE,
    GradeResult,
    grade,
    language_of,
)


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
