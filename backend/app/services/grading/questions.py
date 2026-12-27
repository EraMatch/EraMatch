"""the open questions of a group stage, as the graders will look them up."""
from sqlalchemy import text

from app.api.v1.candidate_assessment import _normalize_github_question
from app.api.v1.candidate_interview import _normalize_questions
from app.services.grading.store import question_hash


async def of_stage(session, stage) -> list[dict]:
    """a fixed number of queries whatever the number of candidates."""
    if stage.stage_type == "assessment":
        found = await _essays(session, stage)
    elif stage.stage_type == "ai_interview":
        found = await _interview(session, stage)
    else:
        found = []
    unique = {}
    for question in found:
        if question["question_text"].strip():
            unique.setdefault(question_hash(question["question_text"]), question)
    return list(unique.values())


def _question(question_text, source, candidate_id=None) -> dict:
    return {"question_text": question_text or "", "source": source, "candidate_id": candidate_id}


async def _rows(session, sql, stage):
    values = {"config": stage.config_id, "group": stage.group_id, "org": stage.organization_id}
    return (await session.execute(text(sql), values)).all()


async def _essays(session, stage) -> list[dict]:
    pool = await _rows(session, """
        SELECT qb.question_text
        FROM assessment_sections s
        JOIN section_question_pool p ON p.section_id = s.section_id
        JOIN question_bank qb ON qb.question_id = p.question_id
        WHERE s.assessment_id = :config AND qb.organization_id = :org
          AND qb.question_type = 'essay' AND p.is_active IS NOT FALSE
    """, stage)
    # what candidates were actually given, github questions included
    assigned = await _rows(session, """
        SELECT q.question_snapshot->>'question_text', q.question_snapshot->'question_config'->>'source',
               ca.candidate_id
        FROM candidate_assigned_questions q
        JOIN ongoing_assessments oa ON oa.session_id = q.session_id
        JOIN candidate_applications ca ON ca.application_id = oa.application_id
        WHERE ca.group_id = :group AND ca.organization_id = :org AND oa.assessment_id = :config
          AND q.question_snapshot->>'question_type' = 'essay'
    """, stage)
    found = [_question(t, "bank") for (t,) in pool]
    found += [
        _question(t, "github", c) if source == "github_analysis" else _question(t, "bank")
        for t, source, c in assigned
    ]

    # candidates who have not started yet, picked the way the start picks them
    try:
        count = int((stage.acceptance_criteria or {}).get("github_questions_count") or 0)
    except (TypeError, ValueError):
        count = 0
    count = max(0, min(count, 30))
    if not count:
        return found
    analyses = await _rows(session, """
        SELECT g.candidate_id, g.analysis_data->'synthesis'->'questions'
        FROM github_analysis g
        JOIN candidate_applications ca ON ca.candidate_id = g.candidate_id
        WHERE ca.group_id = :group AND ca.organization_id = :org AND g.organization_id = :org
    """, stage)
    for candidate_id, raw in analyses:
        picked = [q for q in (_normalize_github_question(r, 0) for r in raw or []) if q][:count]
        found += [
            _question(q["question_text"], "github", candidate_id)
            for q in picked if q["question_type"] == "essay"
        ]
    return found


async def _interview(session, stage) -> list[dict]:
    configs = await _rows(session, """
        SELECT questions FROM ai_interview_configs
        WHERE config_id = :config AND organization_id = :org
    """, stage)
    found = [_question(q["text"], "config") for (data,) in configs for q in _normalize_questions(data)]
    # follow ups and added questions only exist on the responses
    asked = await _rows(session, """
        SELECT ir.question_text, ca.candidate_id
        FROM interview_responses ir
        JOIN ongoing_interviews oi ON oi.session_id = ir.session_id
        JOIN candidate_applications ca ON ca.application_id = oi.application_id
        WHERE ca.group_id = :group AND oi.organization_id = :org AND oi.config_id = :config
    """, stage)
    return found + [_question(t, "response", c) for t, c in asked]
