"""
Live Interview V2 — Judge Agent Pipeline.

POST-SESSION process. Runs asynchronously after a session is marked complete.
Never runs during the live interview.

Pipeline (5 phases):
  A. Segmentation       — split transcript into evidence blocks per dimension
  B. Question Segments  — map transcript turns to questions via pillar_idx
  C. Per-Question Score — score each Q&A pair against sub-criteria (1-3)
  D. Weighted Score     — aggregate per-question → dimension → overall 0-100
  E. Report             — cited quotes + anchor matched + confidence per dimension

Backwards-compatible: dimension-level scoring (Phase A) is preserved as fallback
when bank items are unavailable or per-question scoring fails.
"""

import json
import logging
import math
import os
from datetime import datetime, timezone
from decimal import Decimal
from typing import Optional

from langchain_core.messages import HumanMessage, SystemMessage
from sqlmodel import select

from app.db import get_session
from app.models import (
    LiV2Session,
    LiV2Rubric,
    LiV2Bank,
    LiV2Evaluation,
    GroupStageConfig,
)
from app.services import results
from app.integrations.llm import get_llm
from app.core.config import settings

logger = logging.getLogger("eramatch.live_interview.judge")

_JUDGE_PROVIDER = settings.JUDGE_PRIMARY_PROVIDER or "ollama"
_JUDGE_MODEL = settings.JUDGE_PRIMARY_MODEL or os.getenv("JUDGE_MODEL", "gemma3:12b-cloud")
_FALLBACK_JUDGE_PROVIDER = settings.JUDGE_SECONDARY_PROVIDER or "ollama"
_FALLBACK_JUDGE_MODEL = settings.FALLBACK_JUDGE_MODEL or os.getenv("FALLBACK_JUDGE_MODEL", "gemma3:4b-cloud")


# =============================================================================
# HELPERS — safe numeric conversions
# =============================================================================


class JudgeFailed(Exception):
    """No usable answer from any model. The text is shown to recruiters."""


def _read_score(value) -> float:
    """A 1 to 3 rating. Anything else is a failed answer, not a low rating."""
    score = float(value)
    if not math.isfinite(score) or not 1 <= score <= 3:
        raise ValueError("rating is not between 1 and 3")
    return score


def _anchor(score) -> str:
    return "excellent" if score >= 2.5 else "proficient" if score >= 1.5 else "substandard"


def _safe_int(value, default: int = 0) -> int:
    """Convert a value to int, returning default if conversion fails or value is NaN/Inf."""
    try:
        f = float(value)
        if math.isnan(f) or math.isinf(f):
            return default
        return int(f)
    except (TypeError, ValueError):
        return default


def _normalize_sub_criteria(
    raw_sub_criteria: list, expected_names: list[str]
) -> list[dict]:
    """Normalize and validate LLM-returned sub_criteria scores.

    - Clamp each score to [1, 3]
    - Ensure every expected sub-criterion has an entry
    - Fill missing entries with score=1, covered=False
    """
    result = []
    seen_names = set()

    for sc in raw_sub_criteria:
        if not isinstance(sc, dict):
            continue
        name = str(sc.get("name", ""))
        score = _safe_int(sc.get("score"), default=1)
        score = max(1, min(3, score))
        result.append(
            {
                "name": name,
                "score": score,
                "covered": bool(sc.get("covered", False)),
                "cited_quote": str(sc.get("cited_quote", "")),
            }
        )
        seen_names.add(name.lower().strip())

    for expected_name in expected_names:
        if expected_name.lower().strip() not in seen_names:
            result.append(
                {
                    "name": expected_name,
                    "score": 1,
                    "covered": False,
                    "cited_quote": "",
                }
            )

    return result


# =============================================================================
# ENTRY POINT
# =============================================================================


async def run_judge_pipeline(session_id: str):
    logger.info(f"[Judge] Starting pipeline for session {session_id}")

    # ── Mock LLM path (for E2E tests / CI) ──
    if os.getenv("JUDGE_MOCK_LLM") == "true":
        logger.info(f"[Judge] MOCK mode enabled — skipping real LLM calls")
        try:
            async for db in get_session():
                await _mock_judge_pipeline(db, session_id)
                break
        except Exception as e:
            logger.error(
                f"[Judge] Mock pipeline failed for session {session_id}: {e}",
                exc_info=True,
            )
        return

    try:
        async for db in get_session():
            await _execute_pipeline(db, session_id)
            break
    except Exception as e:
        logger.error(
            f"[Judge] Pipeline failed for session {session_id}: {e}", exc_info=True
        )
        reason = str(e) if isinstance(e, JudgeFailed) else "the interview could not be graded"
        async for db in get_session():
            await _record_failure(db, session_id, reason)
            break


async def _mock_judge_pipeline(db, session_id: str):
    """Produce a deterministic evaluation using pre-computed scores (no LLM calls).

    Activated via JUDGE_MOCK_LLM=true env var.  Used by E2E tests and CI
    so that the judge pipeline can run to completion without requiring
    a real LLM backend.
    """
    result = await db.execute(select(LiV2Session).where(LiV2Session.id == session_id))
    session = result.scalar_one_or_none()
    if not session:
        logger.error("[Judge-Mock] Session %s not found", session_id)
        return

    transcript = session.transcript or []
    if not transcript:
        await _record_failure(db, session_id, "the interview transcript is empty")
        return

    rubric_result = await db.execute(
        select(LiV2Rubric).where(LiV2Rubric.id == session.rubric_id)
    )
    rubric = rubric_result.scalar_one_or_none()
    if not rubric:
        logger.error("[Judge-Mock] Rubric %s not found", session.rubric_id)
        return

    dimensions = rubric.dimensions or []
    if not dimensions:
        logger.warning("[Judge-Mock] No dimensions on rubric — skipping")
        return

    bank_result = await db.execute(
        select(LiV2Bank).where(LiV2Bank.id == session.bank_id)
    )
    bank = bank_result.scalar_one_or_none()
    bank_items = bank.items if bank else []

    candidate_answers = [
        t
        for t in transcript
        if t.get("role") == "candidate" and t.get("text", "").strip()
    ]
    answer_quality = min(len(candidate_answers), 3)

    anchor_map = {0: "substandard", 1: "proficient", 2: "proficient", 3: "excellent"}
    score_map = {0: 1, 1: 2, 2: 2, 3: 3}

    dimension_results = {}
    per_question_results = []

    if bank_items:
        for idx, item in enumerate(bank_items):
            dim_id = item.get(
                "primary_dimension_id",
                dimensions[0].get("dimension_id", "dim_1") if dimensions else "dim_1",
            )
            dim = next(
                (d for d in dimensions if d.get("dimension_id") == dim_id),
                dimensions[0] if dimensions else {},
            )
            dim_name = dim.get("name", dim_id)
            weight = float(dim.get("weight", 1.0 / max(len(dimensions), 1)))

            q_score = float(score_map.get(answer_quality, 2))
            anchor = anchor_map.get(answer_quality, "proficient")

            sub_criteria = item.get("question_rubric", {}).get("sub_criteria", [])
            sub_criteria_names = []
            if isinstance(sub_criteria, list) and sub_criteria:
                if isinstance(sub_criteria[0], dict):
                    sub_criteria_names = [s.get("text", str(s)) for s in sub_criteria]
                else:
                    sub_criteria_names = [str(s) for s in sub_criteria]
            if not sub_criteria_names:
                sub_criteria_names = ["Demonstrate knowledge of the topic"]

            sub_scores = []
            for sc_name in sub_criteria_names:
                cited = ""
                for ca in candidate_answers:
                    if len(ca.get("text", "")) > 20:
                        cited = ca["text"][:120]
                        break
                sub_scores.append(
                    {
                        "name": sc_name,
                        "score": score_map.get(answer_quality, 2),
                        "covered": True,
                        "cited_quote": cited,
                    }
                )

            mock_cited = ""
            for ca in candidate_answers:
                if len(ca.get("text", "")) > 20:
                    mock_cited = ca["text"][:150]
                    break

            per_question_results.append(
                {
                    "question_text": item.get("text", f"Question {idx + 1}"),
                    "question_score": q_score,
                    "dimension_id": dim_id,
                    "dimension_name": dim_name,
                    "sub_criteria": sub_scores,
                    "reasoning": f"Mock evaluation: candidate provided {len(candidate_answers)} substantive responses.",
                    "anchor_matched": anchor,
                    "cited_quote": mock_cited,
                    "weight": weight,
                    "pillar_idx": idx,
                }
            )

        overall_score_pct, overall_score, coverage_ratio, dimension_results = (
            _phase_c_score_with_questions(per_question_results, dimensions)
        )
    else:
        for dim in dimensions:
            dim_id = dim.get("dimension_id", dim.get("name", ""))
            weight = Decimal(str(dim.get("weight", 1.0 / max(len(dimensions), 1))))
            mock_cited = ""
            for ca in candidate_answers:
                if len(ca.get("text", "")) > 20:
                    mock_cited = ca["text"][:150]
                    break
            dimension_results[dim_id] = {
                "score": score_map.get(answer_quality, 2),
                "anchor_matched": anchor_map.get(answer_quality, "proficient"),
                "cited_quote": mock_cited,
                "reasoning": f"Mock evaluation: candidate provided {len(candidate_answers)} substantive responses.",
                "weight": float(weight),
                "dimension_name": dim.get("name", dim_id),
            }

        overall_score_pct, overall_score, coverage_ratio = _phase_c_score(
            dimension_results, dimensions
        )

    pass_mark = await _pass_mark(db, session)
    verdict = None if overall_score is None else _auto_verdict(overall_score * 100, pass_mark)
    meets_criteria = None if overall_score is None else float(overall_score * 100) >= pass_mark
    confidence = _confidence_from_results(dimension_results)

    per_question_results_or_none = (
        per_question_results if per_question_results else None
    )

    await _upsert_evaluation(
        db=db,
        session=session,
        dimension_results=dimension_results,
        overall_score=overall_score,
        overall_score_pct=overall_score_pct,
        coverage_ratio=coverage_ratio,
        verdict=verdict,
        meets_criteria=meets_criteria,
        confidence=confidence,
        per_question_results=per_question_results_or_none,
        transcript=transcript,
        judge_model="mock",
    )

    logger.info(
        f"[Judge-Mock] Completed session {session_id}: "
        f"score={overall_score_pct}% verdict={verdict} confidence={confidence}"
    )

    await _record_total(db, session, overall_score, dimension_results, dimensions, "mock")


async def _live_stage(db, session) -> GroupStageConfig | None:
    res = await db.execute(
        select(GroupStageConfig).where(
            GroupStageConfig.group_id == session.group_id,
            GroupStageConfig.organization_id == session.organization_id,
            GroupStageConfig.stage_type == "live_interview",
        )
    )
    return res.scalars().first()


async def _pass_mark(db, session) -> float:
    stage = await _live_stage(db, session)
    return await results.stage_pass_mark(db, stage) if stage else results.LIVE_PASS_MARK


async def _record(db, session, status: str, score=None, error: str | None = None, meta: dict | None = None) -> None:
    stage = await _live_stage(db, session)
    if stage is None:
        logger.error("[PROGRESS] No live_interview stage for group=%s", session.group_id)
        return
    await results.record_grading(db, session.application_id, stage.stage_id, status, score, error, meta)
    await db.commit()


async def _record_failure(db, session_id: str, reason: str) -> None:
    """A failed judge leaves no score and no evaluation."""
    res = await db.execute(select(LiV2Session).where(LiV2Session.id == session_id))
    session = res.scalar_one_or_none()
    if session:
        await _record(db, session, "grading_failed", error=reason)


async def _record_total(db, session, overall_score, dimension_results: dict, dimensions: list, model: str) -> None:
    """Uses the exact average. Topics nobody asked about are left out and named."""
    meta = {"model": model, "unasked": _unasked(dimension_results, dimensions)}
    if overall_score is None:
        await _record(db, session, "needs_review", error="no rubric topic was covered in the interview", meta=meta)
    else:
        await _record(db, session, "graded", overall_score * 100, meta=meta)


async def _execute_pipeline(db, session_id: str):
    result = await db.execute(select(LiV2Session).where(LiV2Session.id == session_id))
    session = result.scalar_one_or_none()
    if not session:
        logger.error("[Judge] Session %s not found", session_id)
        return

    transcript = session.transcript or []
    if not transcript:
        logger.warning(
            "[Judge] Empty transcript for session %s",
            session_id,
        )
        await _record_failure(db, session_id, "the interview transcript is empty")
        return

    if len(transcript) < 3:
        logger.warning(
            "[Judge] Very short transcript (%d turns) for session %s — confidence will be low",
            len(transcript),
            session_id,
        )

    rubric_result = await db.execute(
        select(LiV2Rubric).where(LiV2Rubric.id == session.rubric_id)
    )
    rubric = rubric_result.scalar_one_or_none()
    if not rubric:
        raise JudgeFailed("the interview rubric is missing")

    dimensions = rubric.dimensions or []
    if not dimensions:
        raise JudgeFailed("the interview rubric has no topics")

    bank_result = await db.execute(
        select(LiV2Bank).where(LiV2Bank.id == session.bank_id)
    )
    bank = bank_result.scalar_one_or_none()
    bank_items = []
    if bank and bank.items:
        bank_items = bank.items
    else:
        logger.warning(
            "[Judge] No bank items for session %s — will use dimension-level scoring only",
            session_id,
        )

    llm = get_llm(_JUDGE_PROVIDER, model=_JUDGE_MODEL, temperature=0.1)
    fallback_llm = get_llm(_FALLBACK_JUDGE_PROVIDER, model=_FALLBACK_JUDGE_MODEL, temperature=0.1)

    transcript_text = _format_transcript(transcript)

    # Track which models actually ran for the judge_model field
    used_models: set[str] = set()

    # --- Phase A: Dimension-level evidence extraction ---
    logger.info(
        "[JUDGE-P1] session=%s entry turns=%d dimensions=%d",
        session_id,
        len(transcript),
        len(dimensions),
    )
    evidence_blocks = await _phase_a_segmentation(
        llm, fallback_llm, transcript_text, dimensions, used_models=used_models
    )
    evidence_with_content = sum(
        1 for v in (evidence_blocks or {}).values() if v and v != "No relevant content found."
    )
    logger.info(
        "[JUDGE-P1] session=%s complete dimensions_with_evidence=%d",
        session_id,
        evidence_with_content,
    )

    # --- Phase B: Per-question segmentation via pillar_idx ---
    question_evidence = _extract_question_evidence(transcript, bank_items)
    per_question_results = []

    # Detect pillar_idx stall: all non-None pillar_idx values are 0 but the bank has
    # multiple questions. This happens when advance_to_next_question was never called
    # (e.g. older sessions, agent tool failure). Discard per-question path and fall back
    # to dimension-level scoring so the whole transcript is evaluated.
    _pillar_indices = {t.get("pillar_idx") for t in transcript if t.get("pillar_idx") is not None}
    _all_stalled = len(bank_items) > 1 and _pillar_indices == {0}
    if _all_stalled:
        logger.warning(
            "[JUDGE-P2-Q] session=%s pillar_idx stall detected (all turns tagged 0, bank=%d) "
            "— falling back to dimension-level scoring",
            session_id,
            len(bank_items),
        )
        question_evidence = []

    logger.info(
        "[JUDGE-P2-Q] session=%s question_segments=%d stalled=%s",
        session_id,
        len(question_evidence),
        _all_stalled,
    )

    # --- Phase C: Per-question scoring ---
    if question_evidence:
        per_question_results = await _phase_b_question(
            llm, fallback_llm, question_evidence, dimensions, used_models=used_models
        )
        logger.info(
            "[JUDGE-P2-Q] session=%s questions_scored=%d",
            session_id,
            len(per_question_results),
        )

        # --- Phase D: Weighted aggregation (per-question → dimension → overall) ---
        overall_score_pct, overall_score, coverage_ratio, dimension_results = (
            _phase_c_score_with_questions(per_question_results, dimensions)
        )
    else:
        # Fallback: dimension-level scoring only (original path)
        logger.info(
            "[JUDGE-P2] session=%s no question evidence — falling back to dimension-level scoring",
            session_id,
        )
        if evidence_blocks is None:
            raise JudgeFailed("the grading models did not answer")
        dimension_results = await _phase_b_anchor_match(
            llm, fallback_llm, evidence_blocks, dimensions, used_models=used_models
        )
        overall_score_pct, overall_score, coverage_ratio = _phase_c_score(
            dimension_results, dimensions
        )

    logger.info(
        "[JUDGE-P3] session=%s score_pct=%s coverage=%.3f",
        session_id,
        overall_score_pct,
        float(coverage_ratio),
    )

    # --- Phase E: Verdict + Confidence ---
    pass_mark = await _pass_mark(db, session)
    verdict = None if overall_score is None else _auto_verdict(overall_score * 100, pass_mark)
    meets_criteria = None if overall_score is None else float(overall_score * 100) >= pass_mark
    confidence = _confidence_from_results(dimension_results)
    logger.info(
        "[JUDGE-P4] session=%s verdict=%s meets_criteria=%s confidence=%s",
        session_id,
        verdict,
        meets_criteria,
        confidence,
    )

    # --- Persist ---
    judge_model = (
        f"{_FALLBACK_JUDGE_MODEL} (fallback; primary failed)"
        if _FALLBACK_JUDGE_MODEL in used_models
        else _JUDGE_MODEL
    )
    evaluation = await _upsert_evaluation(
        db=db,
        session=session,
        dimension_results=dimension_results,
        overall_score=overall_score,
        overall_score_pct=overall_score_pct,
        coverage_ratio=coverage_ratio,
        verdict=verdict,
        meets_criteria=meets_criteria,
        confidence=confidence,
        per_question_results=per_question_results if per_question_results else None,
        transcript=transcript,
        judge_model=judge_model,
    )

    logger.info(
        f"[Judge] Completed session {session_id}: "
        f"score={overall_score_pct}% verdict={verdict} confidence={confidence}"
    )

    await _record_total(db, session, overall_score, dimension_results, dimensions, judge_model)


# =============================================================================
# PHASE A: Segmentation (dimension-level, unchanged)
# =============================================================================


async def _phase_a_segmentation(
    llm,
    fallback_llm,
    transcript_text: str,
    dimensions: list[dict],
    used_models: set[str] | None = None,
) -> dict | None:
    dimension_list = "\n".join(
        f"- {d.get('dimension_id', d.get('name', ''))}: {d.get('name', '')}"
        for d in dimensions
    )

    prompt = f"""You are analyzing a job interview transcript for an AI evaluation system.

TRANSCRIPT:
{transcript_text}

RUBRIC DIMENSIONS:
{dimension_list}

For each dimension, extract the most relevant 2-3 quotes or paraphrases from the candidate's responses.
If there is no relevant content for a dimension, say "No relevant content found."

Respond ONLY with valid JSON in this exact format:
{{
  "<dimension_id>": "<relevant evidence from candidate responses>",
  ...
}}"""

    try:
        resp = await llm.ainvoke([HumanMessage(content=prompt)])
        raw = resp.content.strip().lstrip("```json").lstrip("```").rstrip("```").strip()
        result = json.loads(raw)
        if used_models is not None:
            used_models.add(_JUDGE_MODEL)
        return result
    except Exception as primary_exc:
        logger.warning("[JUDGE-P1] primary failed: %s — trying fallback", primary_exc)
        try:
            resp = await fallback_llm.ainvoke([HumanMessage(content=prompt)])
            raw = (
                resp.content.strip()
                .lstrip("```json")
                .lstrip("```")
                .rstrip("```")
                .strip()
            )
            parsed = json.loads(raw)
            if used_models is not None:
                used_models.add(_FALLBACK_JUDGE_MODEL)
            logger.info("[JUDGE-P1] fallback succeeded")
            return parsed
        except Exception as fallback_exc:
            logger.warning(
                "[JUDGE-P1] both LLMs failed (primary=%s, fallback=%s)",
                primary_exc,
                fallback_exc,
            )
            return None


# =============================================================================
# PHASE B: Question-Evidence Extraction
# =============================================================================


def _extract_question_evidence(
    transcript: list[dict], bank_items: list[dict]
) -> list[dict]:
    """
    Split transcript into per-question Q&A pairs using pillar_idx.
    Each question (pillar) gets the AI question + candidate answer text.

    Returns [{question_text, dimension_id, candidate_answer, sub_criteria, pillar_idx}]
    """
    if not bank_items:
        return []

    question_map: dict[int, dict] = {}
    for idx, item in enumerate(bank_items):
        rubric = item.get("question_rubric") or {}
        raw_sub = rubric.get("sub_criteria", [])
        sub_criteria_names = []
        if isinstance(raw_sub, list) and raw_sub:
            if isinstance(raw_sub[0], dict):
                sub_criteria_names = [s.get("text", str(s)) for s in raw_sub]
            else:
                sub_criteria_names = [str(s) for s in raw_sub]

        question_map[idx] = {
            "question_text": item.get("text", ""),
            "dimension_id": item.get("primary_dimension_id")
            or item.get("dimension_id")
            or item.get("dimension_name")
            or "",
            "sub_criteria": sub_criteria_names
            if sub_criteria_names
            else ["Demonstrate knowledge of the topic"],
            "pillar_idx": idx,
        }

    pillar_turns: dict[int, list[dict]] = {}
    out_of_bounds_indices = set()
    for turn in transcript:
        pidx = turn.get("pillar_idx")
        if pidx is None:
            continue
        if pidx not in question_map:
            out_of_bounds_indices.add(pidx)
        pillar_turns.setdefault(pidx, []).append(turn)

    if out_of_bounds_indices:
        logger.warning(
            "[JUDGE-P2] Found out-of-bounds pillar_idx values: %s (bank has %d items)",
            sorted(out_of_bounds_indices),
            len(bank_items),
        )

    results = []
    for pidx, qinfo in question_map.items():
        turns = pillar_turns.get(pidx, [])
        if not turns:
            continue

        ai_questions = []
        candidate_answers = []
        for turn in turns:
            role = turn.get("role", "")
            text = turn.get("text", "").strip()
            if not text:
                continue
            if role == "agent":
                ai_questions.append(text)
            elif role == "candidate":
                candidate_answers.append(text)

        if not candidate_answers:
            results.append(
                {
                    "question_text": qinfo["question_text"],
                    "dimension_id": qinfo["dimension_id"],
                    "candidate_answer": "",
                    "sub_criteria": qinfo["sub_criteria"],
                    "pillar_idx": pidx,
                }
            )
            continue

        results.append(
            {
                "question_text": qinfo["question_text"],
                "dimension_id": qinfo["dimension_id"],
                "candidate_answer": " ".join(candidate_answers),
                "sub_criteria": qinfo["sub_criteria"],
                "pillar_idx": pidx,
            }
        )

    return results


# =============================================================================
# PHASE C: Per-Question Scoring
# =============================================================================


async def _phase_b_question(
    llm,
    fallback_llm,
    question_evidence: list[dict],
    dimensions: list[dict],
    used_models: set[str] | None = None,
) -> list[dict]:
    """
    Score each question's sub-criteria individually via LLM.

    Returns a list of per-question result dicts:
    [{
        question_text, question_score, dimension_id, dimension_name,
        sub_criteria: [{name, score, covered, cited_quote}],
        reasoning, anchor_matched, cited_quote, weight
    }]
    """
    dim_by_id = {}
    for d in dimensions:
        dim_id = d.get("dimension_id", d.get("name", ""))
        dim_by_id[dim_id] = d

    scored = []
    for qe in question_evidence:
        dim_id = qe["dimension_id"]
        dim = dim_by_id.get(dim_id, {})
        dim_name = dim.get("name", dim_id)
        anchors = dim.get("anchors", {})
        weight = float(dim.get("weight", 1.0 / max(len(dimensions), 1)))
        sub_criteria = qe["sub_criteria"]

        sub_criteria_text = "\n".join(
            f"  {i + 1}. {sc}" for i, sc in enumerate(sub_criteria)
        )
        anchors_text = (
            f"- Substandard (1): {anchors.get('substandard', 'Below expectations')}\n"
            f"- Proficient  (2): {anchors.get('proficient', 'Meets expectations')}\n"
            f"- Excellent   (3): {anchors.get('excellent', 'Exceeds expectations')}"
        )

        prompt = f"""You are a structured interview judge evaluating a SINGLE question-answer pair.

INTERVIEW QUESTION: {qe["question_text"]}

CANDIDATE'S ANSWER: {qe["candidate_answer"]}

RUBRIC DIMENSION: {dim_name}
BEHAVIORAL ANCHORS (frozen by recruiter):
{anchors_text}

SUB-CRITERIA — score EACH one individually:
{sub_criteria_text}

For each sub-criterion:
1. Assign a score (1=Substandard, 2=Proficient, 3=Excellent).
2. Mark whether the candidate addressed it (covered: true/false).
3. Cite a specific quote from the answer supporting the score.

Then provide:
- question_score: average of all sub-criteria scores (1.0-3.0)
- anchor_matched: the best-fitting overall anchor (substandard/proficient/excellent)
- reasoning: 1-2 sentences explaining the overall assessment
- cited_quote: the single most compelling quote from the candidate

Respond ONLY with valid JSON:
{{
  "sub_criteria_scores": [
    {{"name": "<sub-criterion name>", "score": <1|2|3>, "covered": <true|false>, "cited_quote": "<quote>"}}
  ],
  "question_score": <float 1.0-3.0>,
  "anchor_matched": "<substandard|proficient|excellent>",
  "reasoning": "<1-2 sentence explanation>",
  "cited_quote": "<best quote>"
}}"""

        result_base = {
            "question_text": qe["question_text"],
            "dimension_id": dim_id,
            "dimension_name": dim_name,
            "weight": weight,
            "pillar_idx": qe["pillar_idx"],
        }

        try:
            resp = await llm.ainvoke([HumanMessage(content=prompt)])
            raw = (
                resp.content.strip()
                .lstrip("```json")
                .lstrip("```")
                .rstrip("```")
                .strip()
            )
            parsed = json.loads(raw)
            if used_models is not None:
                used_models.add(_JUDGE_MODEL)
            result_base["question_score"] = _read_score(parsed.get("question_score"))
            result_base["anchor_matched"] = _anchor(result_base["question_score"])
            result_base["reasoning"] = parsed.get("reasoning", "")
            result_base["cited_quote"] = parsed.get("cited_quote", "")
            raw_sub_criteria = parsed.get("sub_criteria_scores", [])
            result_base["sub_criteria"] = _normalize_sub_criteria(
                raw_sub_criteria, sub_criteria
            )
        except Exception as primary_exc:
            logger.warning(
                "[JUDGE-P2-Q] pillar %s primary failed: %s — trying fallback",
                qe["pillar_idx"],
                primary_exc,
            )
            try:
                resp = await fallback_llm.ainvoke([HumanMessage(content=prompt)])
                raw = (
                    resp.content.strip()
                    .lstrip("```json")
                    .lstrip("```")
                    .rstrip("```")
                    .strip()
                )
                parsed = json.loads(raw)
                result_base["question_score"] = _read_score(parsed.get("question_score"))
                result_base["anchor_matched"] = _anchor(result_base["question_score"])
                result_base["reasoning"] = parsed.get("reasoning", "")
                result_base["cited_quote"] = parsed.get("cited_quote", "")
                raw_sub_criteria = parsed.get("sub_criteria_scores", [])
                result_base["sub_criteria"] = _normalize_sub_criteria(
                    raw_sub_criteria, sub_criteria
                )
                if used_models is not None:
                    used_models.add(_FALLBACK_JUDGE_MODEL)
                logger.info(
                    "[JUDGE-P2-Q] pillar %s fallback succeeded", qe["pillar_idx"]
                )
            except Exception as fallback_exc:
                logger.warning("[JUDGE-P2-Q] pillar %s both LLMs failed", qe["pillar_idx"])
                raise JudgeFailed("the grading models gave no usable answer") from fallback_exc

        scored.append(result_base)

    return scored


# =============================================================================
# PHASE B (Legacy): Dimension-level Anchor Matching
# =============================================================================


async def _phase_b_anchor_match(
    llm,
    fallback_llm,
    evidence_blocks: dict,
    dimensions: list[dict],
    used_models: set[str] | None = None,
) -> dict:
    """
    Dimension-level scoring (legacy fallback).
    For each dimension, compare extracted evidence vs behavioral anchors.
    """
    scored = {}

    for dim in dimensions:
        dim_id = dim.get("dimension_id", dim.get("name", ""))
        evidence = evidence_blocks.get(dim_id, "No relevant content found.")
        anchors = dim.get("anchors", {})
        weight = float(dim.get("weight", 1.0 / len(dimensions)))

        if not evidence or evidence == "No relevant content found.":
            # nothing about this topic in the interview: left out of the total and named
            continue

        prompt = f"""You are a structured interview judge. Evaluate the candidate's performance on ONE competency dimension.

DIMENSION: {dim.get("name", dim_id)}

BEHAVIORAL ANCHORS (frozen by recruiter):
- Substandard (score 1): {anchors.get("substandard", "Below expectations")}
- Proficient  (score 2): {anchors.get("proficient", "Meets expectations")}
- Excellent   (score 3): {anchors.get("excellent", "Exceeds expectations")}

CANDIDATE EVIDENCE:
{evidence}

Your task:
1. Match the evidence to the most appropriate anchor.
2. Cite a specific quote from the evidence.
3. Explain your reasoning in 1-2 sentences.

CRITICAL: You CANNOT introduce new criteria. Only use the anchors above.

Respond ONLY with valid JSON:
{{
  "score": <1|2|3>,
  "anchor_matched": "<substandard|proficient|excellent>",
  "cited_quote": "<direct quote from candidate>",
  "reasoning": "<1-2 sentence explanation>"
}}"""

        try:
            resp = await llm.ainvoke([HumanMessage(content=prompt)])
            raw = (
                resp.content.strip()
                .lstrip("```json")
                .lstrip("```")
                .rstrip("```")
                .strip()
            )
            parsed = json.loads(raw)
            if used_models is not None:
                used_models.add(_JUDGE_MODEL)
            parsed["score"] = int(_read_score(parsed.get("score")))
            parsed["anchor_matched"] = _anchor(parsed["score"])
            parsed["weight"] = weight
            parsed["dimension_name"] = dim.get("name", dim_id)
            scored[dim_id] = parsed
        except Exception as primary_exc:
            logger.warning(
                "[JUDGE-P2] dimension %s primary failed: %s — trying fallback",
                dim_id,
                primary_exc,
            )
            try:
                resp = await fallback_llm.ainvoke([HumanMessage(content=prompt)])
                raw = (
                    resp.content.strip()
                    .lstrip("```json")
                    .lstrip("```")
                    .rstrip("```")
                    .strip()
                )
                parsed = json.loads(raw)
                parsed["score"] = int(_read_score(parsed.get("score")))
                parsed["anchor_matched"] = _anchor(parsed["score"])
                parsed["weight"] = weight
                parsed["dimension_name"] = dim.get("name", dim_id)
                scored[dim_id] = parsed
                if used_models is not None:
                    used_models.add(_FALLBACK_JUDGE_MODEL)
                logger.info("[JUDGE-P2] dimension %s fallback succeeded", dim_id)
            except Exception as fallback_exc:
                logger.warning("[JUDGE-P2] dimension %s both LLMs failed", dim_id)
                raise JudgeFailed("the grading models gave no usable answer") from fallback_exc

    return scored


# =============================================================================
# PHASE C: Weighted Score
# =============================================================================


def _phase_c_score_with_questions(
    per_question_results: list[dict], dimensions: list[dict]
) -> tuple[int | None, Decimal | None, Decimal, dict]:
    """
    Average the questions of each dimension, then weight the dimensions.

    A dimension without a question is left out, so it can not lower the score.
    Returns (overall_pct, overall_raw, coverage_ratio, dimension_results).
    """
    dim_questions: dict[str, list] = {}
    for qr in per_question_results:
        dim_questions.setdefault(qr.get("dimension_id", ""), []).append(qr)

    dimension_results = {}
    for dim in dimensions:
        dim_id = dim.get("dimension_id", dim.get("name", ""))
        questions = dim_questions.get(dim_id, [])
        if not questions:
            continue
        average = sum(Decimal(str(q["question_score"])) for q in questions) / len(questions)
        quotes = [q["cited_quote"] for q in questions if q.get("cited_quote")]
        reasons = [
            f"[{q.get('question_text', 'Q')[:60]}]: {q['reasoning']}" for q in questions if q.get("reasoning")
        ]
        anchor = _anchor(average)
        dimension_results[dim_id] = {
            # the level is only a label, the total uses the average
            "score": {"substandard": 1, "proficient": 2, "excellent": 3}[anchor],
            "average": float(round(average, 6)),
            "anchor_matched": anchor,
            "cited_quote": quotes[0] if quotes else "",
            "reasoning": "; ".join(reasons),
            "weight": float(dim.get("weight", 1.0 / max(len(dimensions), 1))),
            "dimension_name": dim.get("name", dim_id),
        }
    return *_phase_c_score(dimension_results, dimensions), dimension_results


def _phase_c_score(
    dimension_results: dict, dimensions: list[dict]
) -> tuple[int | None, Decimal | None, Decimal]:
    """Weighted average on the 1 to 3 scale, as 0 to 100: 1 is 0, 2 is 50, 3 is 100."""
    total_weight = Decimal("0")
    weighted_sum = Decimal("0")
    covered = 0
    for result in dimension_results.values():
        weight = Decimal(str(result.get("weight", 0.0)))
        rating = Decimal(str(result.get("average", result["score"])))
        weighted_sum += (rating - 1) / 2 * weight
        total_weight += weight
        covered += result.get("anchor_matched") in ("proficient", "excellent")

    if total_weight == 0:
        return None, None, Decimal("0.0")
    overall = (weighted_sum / total_weight).quantize(Decimal("0.0001"))
    coverage = Decimal(str(round(covered / max(len(dimensions), 1), 3)))
    return int(overall * 100), overall, coverage


def _unasked(dimension_results: dict, dimensions: list[dict]) -> list[str]:
    return [
        d.get("name") or d.get("dimension_id", "")
        for d in dimensions
        if d.get("dimension_id", d.get("name", "")) not in dimension_results
    ]


# =============================================================================
# VERDICTS & CONFIDENCE
# =============================================================================


def _auto_verdict(score_pct, pass_mark: float = 60) -> str:
    """A label around the pass mark, so it can not disagree with it."""
    score = float(score_pct)
    if score < pass_mark:
        return "borderline" if score >= pass_mark - 20 else "fail"
    return "strong_pass" if score >= max(80, pass_mark) else "pass"


def _confidence_from_results(dimension_results: dict) -> str:
    if not dimension_results:
        return "low"
    cited = sum(1 for r in dimension_results.values() if r.get("cited_quote"))
    ratio = cited / len(dimension_results)
    if ratio >= 0.8:
        return "high"
    elif ratio >= 0.5:
        return "medium"
    return "low"


# =============================================================================
# PERSIST
# =============================================================================


async def _upsert_evaluation(
    db,
    session,
    dimension_results: dict,
    overall_score: Decimal | None,
    overall_score_pct: int | None,
    coverage_ratio: Decimal,
    verdict: str | None,
    meets_criteria: bool | None,
    confidence: str,
    per_question_results: Optional[list] = None,
    transcript: Optional[list[dict]] = None,
    judge_model: Optional[str] = None,
) -> LiV2Evaluation:
    existing = await db.execute(
        select(LiV2Evaluation).where(LiV2Evaluation.session_id == session.id)
    )
    evaluation = existing.scalar_one_or_none()

    if not evaluation:
        evaluation = LiV2Evaluation(
            session_id=session.id,
            organization_id=session.organization_id,
        )

    evaluation.overall_score = overall_score
    evaluation.overall_score_pct = overall_score_pct
    evaluation.auto_verdict = verdict
    evaluation.meets_criteria = meets_criteria
    evaluation.coverage_ratio = coverage_ratio
    validation = _validate_evidence_quotes(
        transcript or [], dimension_results, per_question_results or []
    )
    evaluation.dimension_scores = validation["dimension_results"]
    evaluation.evaluation_confidence = confidence
    evaluation.judge_model = judge_model
    evaluation.judged_at = datetime.now(timezone.utc).replace(tzinfo=None)

    if per_question_results is not None:
        evaluation.per_question_results = {
            f"pillar_{qr.get('pillar_idx', idx)}": {
                "question_text": qr.get("question_text"),
                "question_score": qr.get("question_score"),
                "dimension_id": qr.get("dimension_id"),
                "dimension_name": qr.get("dimension_name"),
                "sub_criteria": qr.get("sub_criteria", []),
                "reasoning": qr.get("reasoning"),
                "anchor_matched": qr.get("anchor_matched"),
                "cited_quote": qr.get("cited_quote"),
                "quote_verified": qr.get("quote_verified", False),
                "weight": qr.get("weight"),
            }
            for idx, qr in enumerate(validation["per_question_results"])
        }
    elif evaluation.per_question_results is None:
        evaluation.per_question_results = None

    evaluation.integrity_flags = _build_integrity_flags(
        transcript or [], validation["warnings"]
    )
    evaluation.auto_tags = _build_auto_tags(dimension_results)

    db.add(evaluation)
    await db.commit()
    await db.refresh(evaluation)
    return evaluation


# =============================================================================
# HELPERS
# =============================================================================


def _format_transcript(transcript: list[dict]) -> str:
    lines = []
    for turn in transcript:
        role = turn.get("role", "unknown").upper()
        text = turn.get("text", "").strip()
        if text:
            lines.append(f"{role}: {text}")
    return "\n".join(lines) if lines else "No transcript available."


def _normalize_quote(text: str) -> str:
    return " ".join((text or "").lower().split())


def _quote_exists(quote: str, transcript_text: str) -> bool:
    normalized = _normalize_quote(quote)
    if not normalized:
        return False
    return normalized in transcript_text


def _validate_evidence_quotes(
    transcript: list[dict],
    dimension_results: dict,
    per_question_results: list[dict],
) -> dict:
    transcript_text = _normalize_quote(
        " ".join(
            t.get("text", "")
            for t in transcript
            if t.get("role") in ("candidate", "agent", "ai")
        )
    )
    warnings = []

    validated_dimensions = {}
    for dim_id, result in (dimension_results or {}).items():
        result_copy = dict(result)
        quote = result_copy.get("cited_quote") or ""
        verified = _quote_exists(quote, transcript_text)
        result_copy["quote_verified"] = verified
        if quote and not verified:
            warnings.append(
                {
                    "type": "unverified_dimension_quote",
                    "dimension_id": dim_id,
                    "quote": quote,
                }
            )
        validated_dimensions[dim_id] = result_copy

    validated_questions = []
    for idx, result in enumerate(per_question_results or []):
        result_copy = dict(result)
        quote = result_copy.get("cited_quote") or ""
        verified = _quote_exists(quote, transcript_text)
        result_copy["quote_verified"] = verified
        if quote and not verified:
            warnings.append(
                {
                    "type": "unverified_question_quote",
                    "pillar_idx": result_copy.get("pillar_idx", idx),
                    "quote": quote,
                }
            )
        for sub in result_copy.get("sub_criteria", []) or []:
            if isinstance(sub, dict):
                sub_quote = sub.get("cited_quote") or ""
                sub["quote_verified"] = _quote_exists(sub_quote, transcript_text)
        validated_questions.append(result_copy)

    return {
        "dimension_results": validated_dimensions,
        "per_question_results": validated_questions,
        "warnings": warnings,
    }


def _build_integrity_flags(transcript: list[dict], warnings: list[dict]) -> dict:
    flagged_turns = [
        {
            "elapsed_seconds": t.get("elapsed_seconds"),
            "flags": t.get("flags", []),
            "phase": t.get("phase"),
            "pillar_idx": t.get("pillar_idx"),
        }
        for t in transcript
        if t.get("flagged")
    ]
    control_events = sum(len(t.get("control_trace", [])) for t in transcript)
    candidate_turns = sum(1 for t in transcript if t.get("role") == "candidate")
    return {
        "flagged_turns": flagged_turns,
        "validation_warnings": warnings,
        "control_events": control_events,
        "short_transcript": candidate_turns < 2,
        "empty_transcript": not transcript,
    }


def _build_auto_tags(dimension_results: dict) -> dict:
    strong_on = []
    weak_on = []
    for result in (dimension_results or {}).values():
        name = result.get("dimension_name")
        if not name:
            continue
        if result.get("anchor_matched") == "excellent":
            strong_on.append(name)
        elif result.get("anchor_matched") == "substandard":
            weak_on.append(name)
    return {"strong_on": strong_on, "weak_on": weak_on}
