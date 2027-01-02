"""
The only place that writes candidate results.

ai grades, people decide, and a failure is never a score. grading, human score
and decision each have their own fields, so one can not overwrite another.
functions flush but do not commit: the caller owns the transaction. emails come
back as a list to send after the commit.
"""

from __future__ import annotations

import html
import logging
import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import person_id
from app.core.exceptions import ForbiddenException, NotFoundException
from app.db.session import async_session_factory
from app.models import (
    LiV2Session,
    AIInterviewConfig,
    ApplicationEvent,
    Assessment,
    CandidateAnswer,
    CandidateApplication,
    CandidateAssignedQuestion,
    CandidateGroup,
    CandidateProfile,
    CandidateStageProgress,
    EmailLog,
    GroupStageConfig,
    Hire,
    InterviewResponse,
    Notification,
    Offer,
    OngoingAssessment,
    OngoingInterview,
    OrganizationUser,
    PipelineTransition,
    Position,
    User,
)
from app.schemas.results import HistoryItem
from app.services.email import EmailService
from app.services.grading.engine import stage_meta

logger = logging.getLogger(__name__)

GRADING_STATES = {"grading", "graded", "needs_review", "grading_failed"}
UNFINISHED = {"not_started", "in_progress"}
LIVE_PASS_MARK = 50.0
DEFAULT_PASS_MARK = 70.0
# a grading job older than this was lost, for example in a restart
GRADING_TIMEOUT = timedelta(minutes=30)
APP_STATUS = {"undecided": "screening", "advanced": "screening", "held": "holded", "rejected": "rejected"}
STAGE_TITLES = {"assessment": "Assessment", "ai_interview": "AI Interview", "live_interview": "Live Interview"}


class ResultsError(Exception):
    """A rule says no. Nothing was changed."""

    def __init__(self, code: str, message: str, application_ids: list[UUID] | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.application_ids = application_ids or []


@dataclass
class Mail:
    to: str
    subject: str
    body: str
    log_id: UUID | None = None


@dataclass
class Row:
    app: CandidateApplication
    person: CandidateProfile
    progress: CandidateStageProgress
    later: list[CandidateStageProgress]


def now() -> datetime:
    return datetime.utcnow()


def stage_title(stage_type: str) -> str:
    return STAGE_TITLES.get(stage_type, stage_type.replace("_", " ").title())


def normalize_stage(stage: str) -> str:
    return stage.strip().lower().replace("-", "_").replace(" ", "_")


# ── score, pass mark, verdict ────────────────────────────────────────────────


def _number(value) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _score(value) -> Decimal:
    number = _number(value)
    if number is None or not 0 <= number <= 100:
        raise ValueError("score must be between 0 and 100")
    return Decimal(str(round(number, 2)))


def effective_score(p: CandidateStageProgress | None) -> float | None:
    if p is None:
        return None
    value = p.human_score if p.human_score is not None else p.ai_score
    return float(value) if value is not None else None


def verdict(p: CandidateStageProgress | None, stage_mark: float | None = None) -> str:
    """not_graded, meets or below. stage_mark only covers old rows without a saved mark."""
    score = effective_score(p)
    if score is None:
        return "not_graded"
    if p.pass_mark is not None:
        mark = float(p.pass_mark)
    else:
        mark = DEFAULT_PASS_MARK if stage_mark is None else stage_mark
    return "meets" if score >= mark else "below"


def review_reason(p: CandidateStageProgress | None) -> str | None:
    """Stable code from the grader. For recruiters only."""
    return (p.grading_meta or {}).get("review_reason") if p else None


async def stage_pass_mark(session: AsyncSession, stage: GroupStageConfig) -> float:
    criteria = stage.acceptance_criteria if isinstance(stage.acceptance_criteria, dict) else {}
    own = _number(criteria.get("pass_mark"))
    if own is not None:
        return own
    if stage.stage_type == "live_interview":
        return LIVE_PASS_MARK
    shared = _number(criteria.get("min_technical_score"))
    if shared is not None:
        return shared
    if stage.stage_type == "assessment" and stage.config_id:
        res = await session.execute(select(Assessment.passing_score).where(Assessment.id == stage.config_id))
        passing = _number(res.scalars().first())
        if passing is not None:
            return passing
    return DEFAULT_PASS_MARK


def combined_score(
    stages: list[GroupStageConfig], by_stage: dict[UUID, CandidateStageProgress]
) -> tuple[float | None, list[str]]:
    """Weighted total, only when the group set weights. Missing stages are named, not guessed."""
    weights = {}
    for stage in stages:
        criteria = stage.acceptance_criteria if isinstance(stage.acceptance_criteria, dict) else {}
        weight = _number(criteria.get("weight"))
        if weight and weight > 0:
            weights[stage.stage_id] = weight
    scores = {s.stage_id: effective_score(by_stage.get(s.stage_id)) for s in stages}
    missing = [s.stage_type for s in stages if scores[s.stage_id] is None and (not weights or s.stage_id in weights)]
    if not weights or missing:
        return None, missing
    total = sum(scores[i] * w for i, w in weights.items()) / sum(weights.values())
    return round(total, 1), []


def _sync_old_fields(p: CandidateStageProgress) -> None:
    score = effective_score(p)
    p.score = None if score is None else Decimal(str(score))
    p.max_score = None if score is None else Decimal("100")
    p.passed = None if score is None else verdict(p) == "meets"


# ── loading and events ───────────────────────────────────────────────────────


def add_event(
    session: AsyncSession,
    app: CandidateApplication,
    stage_id: UUID | None,
    type: str,
    from_value,
    to_value,
    *,
    user: User | None = None,
    actor: str | None = None,
    reason: str | None = None,
) -> None:
    session.add(
        ApplicationEvent(
            organization_id=app.organization_id,
            application_id=app.id,
            stage_id=stage_id,
            type=type,
            from_value=None if from_value is None else str(from_value),
            to_value=None if to_value is None else str(to_value),
            reason=reason,
            actor_id=person_id(user),
            actor_type=actor or ("person" if user else "system"),
        )
    )


async def group_stages(session: AsyncSession, group: CandidateGroup) -> list[GroupStageConfig]:
    res = await session.execute(
        select(GroupStageConfig)
        .where(
            GroupStageConfig.group_id == group.id,
            GroupStageConfig.organization_id == group.organization_id,
            GroupStageConfig.state != "inactive",
        )
        .order_by(GroupStageConfig.stage_order)
    )
    return list(res.scalars().all())


def pick_stage(stages: list[GroupStageConfig], name: str) -> GroupStageConfig:
    wanted = normalize_stage(name)
    for stage in stages:
        if stage.stage_type == wanted:
            return stage
    raise NotFoundException(f"Stage '{wanted}' not found for this group")


async def load_rows(
    session: AsyncSession,
    group: CandidateGroup,
    stages: list[GroupStageConfig],
    stage: GroupStageConfig,
    application_ids: list[UUID] | None = None,
    lock: bool = False,
) -> list[Row]:
    """Everyone who reached this stage. With ids, every id must be one of them."""
    query = (
        select(CandidateApplication, CandidateProfile, CandidateStageProgress)
        .join(CandidateProfile, CandidateProfile.id == CandidateApplication.candidate_id)
        .join(CandidateStageProgress, CandidateStageProgress.application_id == CandidateApplication.id)
        .where(
            CandidateApplication.group_id == group.id,
            CandidateApplication.organization_id == group.organization_id,
            CandidateApplication.is_deleted == False,  # noqa: E712
            CandidateStageProgress.stage_id == stage.stage_id,
        )
        .order_by(CandidateApplication.id)
    )
    if application_ids is not None:
        query = query.where(CandidateApplication.id.in_(application_ids))
    if lock:
        # populate_existing: decide on what is stored now, not on what was read before the lock
        query = query.with_for_update(of=[CandidateApplication, CandidateStageProgress]).execution_options(
            populate_existing=True
        )
    found = (await session.execute(query)).all()

    if application_ids is not None:
        missing = set(application_ids) - {app.id for app, _, _ in found}
        if missing:
            raise ResultsError("not_in_stage", "Some candidates have not reached this stage.", sorted(missing))

    later_ids = [s.stage_id for s in stages if s.stage_order > stage.stage_order]
    later: dict[UUID, list[CandidateStageProgress]] = {}
    if later_ids and found:
        res = await session.execute(
            select(CandidateStageProgress)
            .where(
                CandidateStageProgress.stage_id.in_(later_ids),
                CandidateStageProgress.application_id.in_([app.id for app, _, _ in found]),
            )
            .execution_options(populate_existing=lock)
        )
        for p in res.scalars().all():
            later.setdefault(p.application_id, []).append(p)
    return [Row(app, person, p, later.get(app.id, [])) for app, person, p in found]


def require_decider(user: User, group: CandidateGroup, position: Position | None) -> None:
    """Org admins and the assigned hr decide. With nobody assigned, any hr of the organization."""
    if user.role == "admin":
        return
    assigned = {group.assigned_hr_id, position.assigned_hr_id if position else None} - {None}
    if user.role == "hr" and (not assigned or user.id in assigned):
        return
    raise ForbiddenException("Only the assigned HR recruiter or an admin can decide on candidates")


async def check_decider(session: AsyncSession, user: User, group: CandidateGroup) -> None:
    require_decider(user, group, await session.get(Position, group.position_id))


def _has_started(p: CandidateStageProgress) -> bool:
    return (
        p.started_at is not None
        or p.status in ("in_progress", "completed")
        or p.grading_status != "not_started"
        or p.decision != "undecided"
    )


def locked_reason(row: Row) -> tuple[str, str] | None:
    """Why the decision can no longer change, if so."""
    if row.app.status in ("offered", "hired", "withdrawn"):
        return "offer_sent" if row.app.status != "withdrawn" else "withdrawn", f"The candidate is already {row.app.status}."
    if row.progress.decision_sent_at is not None:
        return "already_sent", "The decision was already sent to the candidate."
    if any(_has_started(p) for p in row.later):
        return "next_stage_started", "The candidate already started the next stage."
    return None


def _refuse(rows: list[tuple[Row, tuple[str, str] | None]]) -> None:
    blocked = [(row, why) for row, why in rows if why]
    if blocked:
        code, message = blocked[0][1]
        raise ResultsError(code, message, [row.app.id for row, why in blocked if why[0] == code])


# ── grading (ai and worker) ──────────────────────────────────────────────────


async def _progress_for_update(
    session: AsyncSession, application_id: UUID, stage_id: UUID
) -> CandidateStageProgress | None:
    res = await session.execute(
        select(CandidateStageProgress)
        .where(
            CandidateStageProgress.application_id == application_id,
            CandidateStageProgress.stage_id == stage_id,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return res.scalars().first()


async def mark_started(
    session: AsyncSession,
    application_id: UUID,
    stage_id: UUID,
    session_id: UUID | None = None,
    session_type: str | None = None,
) -> CandidateStageProgress | None:
    """The candidate opened the stage."""
    p = await _progress_for_update(session, application_id, stage_id)
    if p is None or p.status == "completed":
        return p
    p.status = "in_progress"
    p.unlocked_at = p.unlocked_at or now()
    p.started_at = p.started_at or now()
    if session_id:
        p.session_id = session_id
    if session_type:
        p.session_type = session_type
    if p.grading_status == "not_started":
        p.grading_status = "in_progress"
        app = await session.get(CandidateApplication, application_id)
        add_event(session, app, stage_id, "grading_status", "not_started", "in_progress")
    await session.flush()
    return p


async def record_grading(
    session: AsyncSession,
    application_id: UUID,
    stage_id: UUID,
    status: str,
    score=None,
    error: str | None = None,
    meta: dict | None = None,
) -> CandidateStageProgress | None:
    """Store what the grader found. Never touches the decision or a human score."""
    if status not in GRADING_STATES:
        raise ValueError(f"unknown grading status {status}")
    if (status == "graded") != (score is not None):
        raise ValueError("only graded work has a score")
    new_score = _score(score) if score is not None else None

    p = await _progress_for_update(session, application_id, stage_id)
    if p is None:
        logger.warning("no stage progress for application=%s stage=%s", application_id, stage_id)
        return None
    if p.grading_status == "not_completed":
        return p  # the stage was closed before this work arrived

    old_status, old_score = p.grading_status, p.ai_score
    p.ai_score = new_score
    p.grading_error = error
    if meta is not None:
        p.grading_meta = meta
    # a person already gave a score, so nothing is waiting for the ai
    p.grading_status = "graded" if p.human_score is not None else status
    p.status = "completed"
    p.completed_at = p.completed_at or now()
    if new_score is not None:
        # a decided result keeps the mark it was decided with
        if p.pass_mark is None or p.decision == "undecided":
            p.pass_mark = Decimal(str(await stage_pass_mark(session, await session.get(GroupStageConfig, stage_id))))
        if p.human_score is None:
            p.result_origin = "ai"
    _sync_old_fields(p)

    app = await session.get(CandidateApplication, application_id)
    if new_score is not None and old_score != new_score:
        add_event(session, app, stage_id, "ai_score", old_score, new_score, actor="ai")
    if old_status != p.grading_status:
        actor = "system" if status == "grading" else "ai"
        add_event(session, app, stage_id, "grading_status", old_status, p.grading_status, actor=actor, reason=error)
    await session.flush()
    return p


async def _stage_of(session: AsyncSession, application_id: UUID, stage_type: str) -> GroupStageConfig | None:
    res = await session.execute(
        select(GroupStageConfig)
        .join(CandidateApplication, CandidateApplication.group_id == GroupStageConfig.group_id)
        .where(CandidateApplication.id == application_id, GroupStageConfig.stage_type == stage_type)
        .order_by((GroupStageConfig.state == "inactive").asc(), GroupStageConfig.stage_order)
        .limit(1)
    )
    return res.scalars().first()


async def record_assessment(session: AsyncSession, session_id: UUID, finished: bool) -> str | None:
    """Total up an assessment. There is no total until every answer is resolved."""
    res = await session.execute(
        select(OngoingAssessment)
        .where(OngoingAssessment.id == session_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    attempt = res.scalars().first()
    if attempt is None:
        return None
    stage = await _stage_of(session, attempt.application_id, "assessment")

    answers = (
        (await session.execute(select(CandidateAnswer).where(CandidateAnswer.session_id == session_id)))
        .scalars()
        .all()
    )
    open_answers = [a for a in answers if a.points_earned is None]
    maximum = float(attempt.max_points or sum(a.points_max or 0 for a in answers))
    status, score, error = "graded", None, None
    if not finished:
        status = "grading"
    elif open_answers:
        states = [_saved(a.answer_data).get("grading_status") for a in open_answers]
        # one that failed can be retried, so it goes before the ones that need a person
        status = "needs_review" if all(s == "needs_review" for s in states) else "grading_failed"
        what = "need a person to grade them" if status == "needs_review" else "could not be graded"
        error = f"{len(open_answers)} of {len(answers)} answers {what}"
    elif maximum <= 0:
        status, error = "needs_review", "the assessment has no points to score"
    else:
        earned = sum(float(a.points_earned) for a in answers)
        score = min(100.0, max(0.0, earned / maximum * 100))
        attempt.total_points = int(earned)
    attempt.total_score = None if score is None else Decimal(str(round(score, 2)))
    if stage is not None:
        gradings = [g for a in answers if (g := _saved(a.answer_data).get("grading"))]
        meta = stage_meta(gradings, status == "needs_review") if finished else None
        await record_grading(session, attempt.application_id, stage.stage_id, status, score, error, meta)
    await session.flush()
    return status


def _saved(value) -> dict:
    return value if isinstance(value, dict) else {}


def _question_ids(questions) -> list[str]:
    if isinstance(questions, dict):
        questions = questions.get("items") or questions.get("questions") or []
    ids = []
    for i, q in enumerate(questions if isinstance(questions, list) else [], start=1):
        ids.append(str(q.get("id", f"q{i}")) if isinstance(q, dict) else f"q{i}")
    return ids


async def latest_answers(session: AsyncSession, session_id: UUID) -> list[InterviewResponse]:
    """The last recording of each question. Earlier takes do not count."""
    res = await session.execute(
        select(InterviewResponse)
        .where(InterviewResponse.session_id == session_id)
        .order_by(InterviewResponse.question_order, InterviewResponse.retake_number, InterviewResponse.answered_at)
        .execution_options(populate_existing=True)
    )
    return list({r.question_id: r for r in res.scalars().all()}.values())


async def record_interview(session: AsyncSession, session_id: UUID) -> str | None:
    """Total up a recorded interview over every assigned question, once all answers are resolved."""
    # the lock makes the last answer and the submit button wait for each other
    res = await session.execute(
        select(OngoingInterview)
        .where(OngoingInterview.session_id == session_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    attempt = res.scalars().first()
    if attempt is None or attempt.status != "completed":
        return None
    stage_type = "ai_interview" if attempt.interview_type == "recorded" else "live_interview"
    stage = await _stage_of(session, attempt.application_id, stage_type)
    config = await session.get(AIInterviewConfig, attempt.config_id)
    answers = await latest_answers(session, session_id)
    assigned = max(len(_question_ids(config.questions if config else None)), len(answers))

    waiting = [a for a in answers if a.processing_status in ("pending", "processing")]
    gradings = [_saved(a.ai_feedback).get("grading") or {} for a in answers]
    no_score = [(a, g) for a, g in zip(answers, gradings) if a not in waiting and (a.processing_status != "completed" or a.ai_score is None)]
    review = [a for a, g in no_score if a.processing_status == "completed" and g.get("status") == "needs_review"]
    failed = [a for a, _ in no_score if a not in review]
    status, score, error = "graded", None, None
    if waiting:
        status = "grading"
    elif failed:
        status, error = "grading_failed", f"{len(failed)} of {assigned} answers could not be graded"
    elif review:
        status, error = "needs_review", f"{len(review)} of {assigned} answers need a person to grade them"
    elif not answers:
        status, error = "needs_review", "no answers were received"
    else:
        score = sum(float(a.ai_score) for a in answers) / assigned
    attempt.overall_score = None if score is None else Decimal(str(round(score, 2)))
    if stage is not None:
        meta = {
            "assigned": assigned,
            "answered": len(answers),
            **stage_meta([g for g in gradings if g], status == "needs_review"),
        }
        await record_grading(session, attempt.application_id, stage.stage_id, status, score, error, meta)
    await session.flush()
    return status


# ── people: score, decide, undo ──────────────────────────────────────────────


def _reason(reason: str | None) -> str | None:
    return (reason or "").strip() or None


async def override_score(
    session: AsyncSession, user: User, group: CandidateGroup, stage_name: str, application_id: UUID, score, reason
) -> CandidateStageProgress:
    reason = _reason(reason)
    if not reason:
        raise ResultsError("reason_required", "Give a reason for the new score.", [application_id])
    try:
        value = _score(score)
    except ValueError:
        raise ResultsError("invalid_score", "The score must be between 0 and 100.", [application_id])
    stages = await group_stages(session, group)
    stage = pick_stage(stages, stage_name)
    row = (await load_rows(session, group, stages, stage, [application_id], lock=True))[0]
    p = row.progress
    if p.grading_status in UNFINISHED:
        raise ResultsError("not_finished", "The candidate has not finished this stage.", [application_id])

    old = effective_score(p)
    if p.grading_status != "graded":
        # keeps the trace that this one needed a person
        add_event(session, row.app, stage.stage_id, "grading_status", p.grading_status, "graded", user=user, reason=reason)
    p.human_score = value
    p.human_score_reason = reason
    p.human_score_by = person_id(user)
    p.human_score_at = now()
    p.grading_status = "graded"
    p.result_origin = "human"
    if p.pass_mark is None:
        p.pass_mark = Decimal(str(await stage_pass_mark(session, stage)))
    _sync_old_fields(p)
    add_event(session, row.app, stage.stage_id, "human_score", old, float(value), user=user, reason=reason)
    await session.flush()
    return p


def _set_status(session: AsyncSession, user: User, row: Row, status: str, reason: str | None) -> None:
    """Application status, plus the row the old activity log reads."""
    if row.app.status == status:
        return
    session.add(
        PipelineTransition(
            application_id=row.app.id,
            organization_id=row.app.organization_id,
            from_status=row.app.status,
            to_status=status,
            triggered_by_user_id=person_id(user),
            reason=reason,
        )
    )
    row.app.status = status


async def _withdraw_next(session: AsyncSession, row: Row) -> None:
    for p in row.later:
        if not _has_started(p):
            await session.delete(p)
    row.later = [p for p in row.later if _has_started(p)]


async def decide(
    session: AsyncSession,
    user: User,
    group: CandidateGroup,
    stage_name: str,
    application_ids: list[UUID],
    decision: str,
    reason: str | None = None,
) -> int:
    """Apply one decision to exactly the given people, or to nobody."""
    if decision not in ("advanced", "held", "rejected"):
        raise ResultsError("invalid_decision", "Unknown decision.")
    await check_decider(session, user, group)
    reason = _reason(reason)
    ids = list(dict.fromkeys(application_ids))
    stages = await group_stages(session, group)
    stage = pick_stage(stages, stage_name)
    rows = await load_rows(session, group, stages, stage, ids, lock=True)
    rows = [r for r in rows if r.progress.decision != decision]
    mark = await stage_pass_mark(session, stage)

    _refuse([(r, locked_reason(r)) for r in rows])
    if decision == "rejected" and not reason:
        raise ResultsError("reason_required", "Give a reason for the rejection.", ids)
    if decision == "advanced":
        ungraded = [r.app.id for r in rows if effective_score(r.progress) is None]
        if ungraded:
            raise ResultsError("no_score", "Some candidates have no score yet. Add a score first.", ungraded)
        below = [r.app.id for r in rows if verdict(r.progress, mark) == "below"]
        if below and not reason:
            raise ResultsError("reason_required", "Some candidates are below the pass mark. Give a reason.", below)

    upcoming = next((s for s in stages if s.stage_order > stage.stage_order), None)
    for row in rows:
        p = row.progress
        add_event(session, row.app, stage.stage_id, "decision", p.decision, decision, user=user, reason=reason)
        p.decision = decision
        p.decision_reason = reason
        p.decision_by = person_id(user)
        p.decision_at = now()
        _set_status(session, user, row, APP_STATUS[decision], reason)
        if decision != "advanced":
            await _withdraw_next(session, row)
        elif upcoming is not None and not any(n.stage_id == upcoming.stage_id for n in row.later):
            # in a running stage the row stays locked until the decision is sent
            status = "locked" if upcoming.state == "active" else "unlocked"
            session.add(CandidateStageProgress(application_id=row.app.id, stage_id=upcoming.stage_id, status=status))
    await session.flush()
    return len(rows)


async def undo(
    session: AsyncSession,
    user: User,
    group: CandidateGroup,
    stage_name: str,
    application_ids: list[UUID],
    reason: str | None = None,
) -> int:
    await check_decider(session, user, group)
    stages = await group_stages(session, group)
    stage = pick_stage(stages, stage_name)
    rows = await load_rows(session, group, stages, stage, list(dict.fromkeys(application_ids)), lock=True)
    nothing = ("not_decided", "There is no decision to undo.")
    _refuse([(r, nothing if r.progress.decision == "undecided" else locked_reason(r)) for r in rows])
    for row in rows:
        p = row.progress
        add_event(session, row.app, stage.stage_id, "decision_undone", p.decision, "undecided", user=user, reason=reason)
        p.decision = "undecided"
        p.decision_reason = p.decision_by = p.decision_at = None
        _set_status(session, user, row, APP_STATUS["undecided"], reason or "decision undone")
        await _withdraw_next(session, row)
    await session.flush()
    return len(rows)


# ── telling the candidate ────────────────────────────────────────────────────


def _mail_body(name: str, *lines: str) -> str:
    text = "".join(f"<p>{html.escape(line)}</p>" for line in lines)
    return f"<html><body><p>Hello {html.escape(name)},</p>{text}<p>The EraMatch Recruiting Team</p></body></html>"


async def deliver(mails: list[Mail]) -> None:
    """call after the commit, the log rows must exist"""
    done: dict[str, list[UUID]] = {}
    for mail in mails:
        try:
            status = await EmailService.send_email_async(mail.subject, mail.to, mail.body)
        except Exception:
            logger.exception("candidate email was not sent")
            status = "failed"
        if mail.log_id:
            done.setdefault(status, []).append(mail.log_id)
    if not done:
        return
    try:
        async with async_session_factory() as session:
            for status, ids in done.items():
                await session.execute(
                    update(EmailLog)
                    .where(EmailLog.id.in_(ids))
                    .values(status=status, sent_at=now() if status == "sent" else None)
                )
            await session.commit()
    except Exception:
        # the emails are out already, so the request must not fail
        logger.exception("could not save the email status")


def _notify(session: AsyncSession, app: CandidateApplication, person, stage_type: str, type: str, title: str, message: str) -> None:
    session.add(
        Notification(
            organization_id=app.organization_id,
            recipient_candidate_id=person.id,
            type=type,
            title=title,
            message=message,
            data={"stage": stage_type, "group_id": str(app.group_id), "application_id": str(app.id)},
        )
    )


def _log_mail(session: AsyncSession, app: CandidateApplication, mail: Mail, template: str) -> Mail:
    log = EmailLog(
        organization_id=app.organization_id,
        recipient_email=mail.to,
        subject=mail.subject,
        template_type=template,
        status="queued",
    )
    session.add(log)
    mail.log_id = log.id
    return mail


def interview_time(live: LiV2Session) -> str:
    """the time as the recruiter chose it, with its zone"""
    zone = live.time_zone or "UTC"
    local = live.scheduled_at.replace(tzinfo=timezone.utc).astimezone(ZoneInfo(zone))
    return f"{local:%A %d %B %Y, %H:%M} ({zone})"


def interview_plan(live: LiV2Session | None) -> dict:
    if live is None:
        return {}
    at = live.scheduled_at.replace(tzinfo=timezone.utc) if live.scheduled_at else None
    return {
        "interview_at": at,
        "interview_time_zone": live.time_zone,
        "interview_minutes": live.planned_minutes,
        "meeting_link": live.meeting_link,
    }


async def open_interviews(session: AsyncSession, application_ids: list[UUID]) -> dict[UUID, LiV2Session]:
    if not application_ids:
        return {}
    res = await session.execute(
        select(LiV2Session)
        .where(LiV2Session.application_id.in_(application_ids), LiV2Session.state.in_(("pending", "in_progress")))
        .order_by(LiV2Session.created_at)
    )
    return {live.application_id: live for live in res.scalars().all()}


async def interview_planned(
    session: AsyncSession,
    user: User,
    app: CandidateApplication,
    person: CandidateProfile,
    stage_id: UUID | None,
    live: LiV2Session,
    before: datetime | None,
    changed: bool,
) -> Mail:
    """record the plan and tell the candidate. the caller commits, then delivers"""
    was = f"{before:%Y-%m-%d %H:%M} UTC" if before else None
    at = f"{live.scheduled_at:%Y-%m-%d %H:%M} UTC" if live.scheduled_at else "any time"
    same = was == at
    add_event(
        session, app, stage_id, "interview_scheduled", None if same else was, at, user=user,
        reason="same time, new length or link" if same else None,
    )

    if live.scheduled_at:
        lines = [
            f"Your live interview {'is now' if changed else 'is'} on {interview_time(live)}.",
            f"It is planned for {live.planned_minutes} minutes.",
        ]
    else:
        lines = ["Your live interview is open. You can join when you are ready."]
    lines.append(
        f"Meeting link: {live.meeting_link}" if live.meeting_link else "Join from your home page in the candidate portal."
    )
    title = "Live interview changed" if changed else "Live interview"
    _notify(session, app, person, "live_interview", "interview_scheduled", title, " ".join(lines))
    mail = Mail(person.email, f"EraMatch: {title.lower()}", _mail_body(person.full_name, *lines))
    await session.flush()
    return _log_mail(session, app, mail, "interview_scheduled")


async def invite(
    session: AsyncSession, app: CandidateApplication, person: CandidateProfile, stage: GroupStageConfig
) -> Mail | None:
    """Open a running stage for one person. Returns the email, or nothing if they were already invited."""
    p = await _progress_for_update(session, app.id, stage.stage_id)
    if p is None:
        p = CandidateStageProgress(application_id=app.id, stage_id=stage.stage_id)
        session.add(p)
    if p.status == "completed":
        return None
    if p.status in ("locked", "not_started"):
        p.status = "unlocked"
    p.unlocked_at = p.unlocked_at or now()
    if stage.stage_type == "assessment":
        p.session_type = p.session_type or "assessment"

    if stage.config_id and stage.stage_type == "assessment":
        res = await session.execute(
            select(OngoingAssessment.id).where(
                OngoingAssessment.application_id == app.id, OngoingAssessment.assessment_id == stage.config_id
            )
        )
        if not res.scalars().first():
            session.add(
                OngoingAssessment(
                    assessment_id=stage.config_id,
                    application_id=app.id,
                    organization_id=app.organization_id,
                    assigned_questions={},
                    status="not_started",
                )
            )
    elif stage.config_id and stage.stage_type == "ai_interview":
        res = await session.execute(
            select(OngoingInterview.session_id).where(
                OngoingInterview.application_id == app.id, OngoingInterview.config_id == stage.config_id
            )
        )
        if not res.scalars().first():
            session.add(
                OngoingInterview(
                    config_id=stage.config_id,
                    application_id=app.id,
                    organization_id=app.organization_id,
                    interview_type="recorded",
                    status="not_started",
                )
            )
    if app.status == "applied":
        app.status = "screening"

    kind = f"{stage.stage_type}_invitation"
    known = await session.execute(
        select(Notification.id).where(
            Notification.recipient_candidate_id == person.id,
            Notification.type == kind,
            Notification.data["application_id"].astext == str(app.id),
        )
    )
    if known.scalars().first():
        return None
    title = stage_title(stage.stage_type)
    message = f"You have been invited to complete the {title} stage for your application. Please log in to your candidate portal to begin."
    _notify(session, app, person, stage.stage_type, kind, f"Invitation: {title}", message)
    mail = Mail(person.email, f"Action Required: EraMatch {title} Invitation", _mail_body(person.full_name, message))
    await session.flush()
    return _log_mail(session, app, mail, "stage_invitation")


async def send_outcomes(
    session: AsyncSession, user: User, group: CandidateGroup, stage_name: str, application_ids: list[UUID]
) -> tuple[int, list[Mail]]:
    """Release decisions to candidates. A hold is never sent."""
    await check_decider(session, user, group)
    stages = await group_stages(session, group)
    stage = pick_stage(stages, stage_name)
    rows = await load_rows(session, group, stages, stage, list(dict.fromkeys(application_ids)), lock=True)
    checks = {
        "undecided": ("not_decided", "Some candidates have no decision yet."),
        "held": ("held_not_sent", "A hold is not sent to candidates."),
    }
    _refuse([(r, checks.get(r.progress.decision)) for r in rows])
    rows = [r for r in rows if r.progress.decision_sent_at is None]

    position = await session.get(Position, group.position_id)
    title = position.job_title if position else "your application"
    upcoming = next((s for s in stages if s.stage_order > stage.stage_order), None)
    mails: list[Mail] = []
    for row in rows:
        p = row.progress
        p.decision_sent_at = now()
        add_event(session, row.app, stage.stage_id, "outcome_sent", None, p.decision, user=user)
        if p.decision == "advanced" and upcoming is not None and upcoming.state == "active":
            mail = await invite(session, row.app, row.person, upcoming)
        else:
            if p.decision == "advanced":
                kind, message = "application_advanced", f"You passed the {stage_title(stage.stage_type)} stage for {title}. We will contact you about the next step."
            else:
                kind, message = "application_rejected", f"Thank you for your time. We will not be moving forward with your application for {title}."
            _notify(session, row.app, row.person, stage.stage_type, kind, "Application Update", message)
            mail = _log_mail(
                session,
                row.app,
                Mail(row.person.email, f"Application Update: {title}", _mail_body(row.person.full_name, message)),
                kind,
            )
        if mail:
            mails.append(mail)
    await session.flush()
    return len(rows), mails


# ── retry, close, extend, pass mark ──────────────────────────────────────────


async def retry(
    session: AsyncSession, user: User, group: CandidateGroup, stage_name: str, application_ids: list[UUID]
) -> list[tuple[str, UUID]]:
    """Mark failed gradings as running again. Returns (stage type, session id) jobs to start after commit."""
    stages = await group_stages(session, group)
    stage = pick_stage(stages, stage_name)
    rows = await load_rows(session, group, stages, stage, list(dict.fromkeys(application_ids)), lock=True)

    def why(row: Row):
        p = row.progress
        lost = p.grading_status == "grading" and p.completed_at and p.completed_at < now() - GRADING_TIMEOUT
        if p.grading_status not in ("grading_failed", "needs_review") and not lost:
            return "nothing_to_retry", "Only failed gradings can be retried."
        if p.session_id is None:
            return "nothing_to_grade", "There is no submitted work to grade."
        return None

    _refuse([(r, why(r)) for r in rows])
    jobs = []
    for row in rows:
        p = row.progress
        add_event(session, row.app, stage.stage_id, "grading_status", p.grading_status, "grading", user=user)
        p.grading_status = "grading"
        p.grading_error = None
        p.completed_at = now()
        jobs.append((stage.stage_type, p.session_id))
    await session.flush()
    return jobs


def _is_unfinished(p: CandidateStageProgress, at: datetime) -> bool:
    if p.grading_status not in UNFINISHED or p.status == "completed":
        return False
    return p.extended_until is None or p.extended_until <= at


def _set_not_completed(session: AsyncSession, row: Row, user: User | None, reason: str | None = None) -> None:
    p = row.progress
    add_event(session, row.app, p.stage_id, "grading_status", p.grading_status, "not_completed", user=user, reason=reason)
    p.grading_status = "not_completed"
    p.status = "completed"  # shuts the stage for the candidate; there is no score and no completed_at
    _sync_old_fields(p)


async def close_stage(
    session: AsyncSession, user: User, group: CandidateGroup, stage_name: str, preview: bool
) -> tuple[list[Row], int]:
    """People who did not finish become not_completed. Never creates a score or a decision."""
    stages = await group_stages(session, group)
    stage = pick_stage(stages, stage_name)
    rows = await load_rows(session, group, stages, stage, lock=not preview)
    grading = sum(r.progress.grading_status == "grading" for r in rows)
    unfinished = [r for r in rows if _is_unfinished(r.progress, now())]
    if preview:
        return unfinished, grading
    stage.state = "closed"
    stage.closed_at = now()
    for row in unfinished:
        _set_not_completed(session, row, user)
    await session.flush()
    return unfinished, grading


async def expire_extensions(session: AsyncSession, group: CandidateGroup, stage: GroupStageConfig) -> int:
    """Extra time that ran out after the stage was closed."""
    if stage.state != "closed":
        return 0
    stages = await group_stages(session, group)
    ended = [
        r
        for r in await load_rows(session, group, stages, stage, lock=True)
        if r.progress.extended_until and _is_unfinished(r.progress, now())
    ]
    for row in ended:
        _set_not_completed(session, row, None, "extra time ended")
    await session.flush()
    return len(ended)


async def extend(
    session: AsyncSession, user: User, group: CandidateGroup, stage_name: str, application_ids: list[UUID], hours: int
) -> int:
    stages = await group_stages(session, group)
    stage = pick_stage(stages, stage_name)
    if stage.state == "not_started":
        raise ResultsError("stage_not_started", "This stage has not started yet.", application_ids)
    rows = await load_rows(session, group, stages, stage, list(dict.fromkeys(application_ids)), lock=True)

    def why(row: Row):
        if row.progress.decision != "undecided":
            return "already_decided", "Undo the decision before giving more time."
        if row.progress.grading_status not in UNFINISHED | {"not_completed"} or row.progress.human_score is not None:
            return "already_finished", "Some candidates already finished this stage."
        return None

    _refuse([(r, why(r)) for r in rows])
    until = now() + timedelta(hours=hours)
    for row in rows:
        p = row.progress
        add_event(session, row.app, stage.stage_id, "extended", p.extended_until, until, user=user)
        p.extended_until = until
        started = p.started_at is not None
        p.status = "in_progress" if started else "unlocked"
        reopened = "in_progress" if started else "not_started"
        if p.grading_status != reopened:
            add_event(session, row.app, stage.stage_id, "grading_status", p.grading_status, reopened, user=user)
        p.grading_status = reopened
    await session.flush()
    return len(rows)


async def set_pass_mark(
    session: AsyncSession, user: User, group: CandidateGroup, stage_name: str, value: float
) -> float:
    """New mark for the stage. Results that are already decided keep the mark they were decided with."""
    if _number(value) is None or not 0 <= value <= 100:
        raise ResultsError("invalid_pass_mark", "The pass mark must be between 0 and 100.")
    stages = await group_stages(session, group)
    stage = pick_stage(stages, stage_name)
    # a new dict, because a changed json object in place is not saved
    stage.acceptance_criteria = {**(stage.acceptance_criteria or {}), "pass_mark": float(value)}
    for row in await load_rows(session, group, stages, stage, lock=True):
        p = row.progress
        if p.decision != "undecided" or effective_score(p) is None:
            continue
        if p.pass_mark is not None and float(p.pass_mark) == float(value):
            continue
        add_event(session, row.app, stage.stage_id, "pass_mark", p.pass_mark, float(value), user=user)
        p.pass_mark = Decimal(str(value))
        _sync_old_fields(p)
    await session.flush()
    return float(value)


async def set_weights(
    session: AsyncSession, user: User, group: CandidateGroup, weights: dict[str, float]
) -> dict[str, float]:
    if any(_number(w) is None or w < 0 for w in weights.values()):
        raise ResultsError("invalid_weight", "Weights must be zero or more.")
    stages = await group_stages(session, group)
    wanted = {pick_stage(stages, name).stage_id: float(w) for name, w in weights.items()}
    for stage in stages:
        criteria = {k: v for k, v in (stage.acceptance_criteria or {}).items() if k != "weight"}
        if wanted.get(stage.stage_id):
            criteria["weight"] = wanted[stage.stage_id]
        stage.acceptance_criteria = criteria
    await session.flush()
    return {s.stage_type: s.acceptance_criteria["weight"] for s in stages if "weight" in s.acceptance_criteria}


async def held_stage(
    session: AsyncSession, stages: list[GroupStageConfig], application_id: UUID
) -> GroupStageConfig | None:
    res = await session.execute(
        select(CandidateStageProgress.stage_id).where(
            CandidateStageProgress.application_id == application_id, CandidateStageProgress.decision == "held"
        )
    )
    held = set(res.scalars().all())
    return next((s for s in reversed(stages) if s.stage_id in held), None)


async def reject_on_archive(
    session: AsyncSession, user: User, app: CandidateApplication, reason: str = "group archived"
) -> None:
    """The group is over: whoever is left is told no, whatever stage they reached."""
    res = await session.execute(
        select(CandidateStageProgress)
        .join(GroupStageConfig, GroupStageConfig.stage_id == CandidateStageProgress.stage_id)
        .where(CandidateStageProgress.application_id == app.id, GroupStageConfig.group_id == app.group_id)
        .order_by(GroupStageConfig.stage_order.desc())
        .limit(1)
        .with_for_update(of=CandidateStageProgress)
    )
    p = res.scalars().first()
    add_event(
        session, app, p.stage_id if p else None, "decision", p.decision if p else app.status, "rejected",
        user=user, reason=reason,
    )
    if p is not None:
        p.decision, p.decision_reason, p.decision_by, p.decision_at = "rejected", reason, person_id(user), now()
        p.decision_sent_at = now()
    app.status = "rejected"
    session.add(app)


async def group_combined_score(session: AsyncSession, app: CandidateApplication) -> float | None:
    group = await session.get(CandidateGroup, app.group_id)
    stages = await group_stages(session, group)
    res = await session.execute(select(CandidateStageProgress).where(CandidateStageProgress.application_id == app.id))
    return combined_score(stages, {p.stage_id: p for p in res.scalars().all()})[0]


async def reset_attempt(session: AsyncSession, user: User, application_id: UUID, stage_type: str) -> int:
    """Clear an attempt so the candidate can start again. The history keeps the old score."""
    res = await session.execute(
        select(CandidateStageProgress, CandidateApplication)
        .join(GroupStageConfig, GroupStageConfig.stage_id == CandidateStageProgress.stage_id)
        .join(CandidateApplication, CandidateApplication.id == CandidateStageProgress.application_id)
        .where(CandidateStageProgress.application_id == application_id, GroupStageConfig.stage_type == stage_type)
        .with_for_update(of=CandidateStageProgress)
    )
    rows = res.all()
    if any(p.decision != "undecided" for p, _ in rows):
        raise ResultsError("already_decided", "Undo the decision before resetting this stage.", [application_id])
    for p, app in rows:
        add_event(session, app, p.stage_id, "attempt_reset", effective_score(p), None, user=user)
        if p.grading_status != "not_started":
            add_event(session, app, p.stage_id, "grading_status", p.grading_status, "not_started", user=user)
        p.status, p.grading_status = "unlocked", "not_started"
        p.unlocked_at = now()
        for name in (
            "session_id", "started_at", "completed_at", "ai_score", "human_score", "human_score_reason",
            "human_score_by", "human_score_at", "pass_mark", "grading_error", "grading_meta", "result_origin",
        ):
            setattr(p, name, None)
        _sync_old_fields(p)
    await session.flush()
    return len(rows)


# ── reading ──────────────────────────────────────────────────────────────────


def _evidence_url(group: CandidateGroup, stage_type: str, p: CandidateStageProgress) -> str | None:
    if p.session_id is None:
        return None
    if stage_type == "live_interview" and p.session_type == "live_interview":
        return f"/api/v1/live-interview-v2/session/{p.session_id}"
    return f"/api/v1/recruiter/groups/{group.id}/results/evidence/{p.application_id}?stage={stage_type}"


async def list_results(
    session: AsyncSession, group: CandidateGroup, stage_name: str, application_ids: list[UUID] | None = None
) -> dict:
    stages = await group_stages(session, group)
    stage = pick_stage(stages, stage_name)
    mark = await stage_pass_mark(session, stage)
    rows = await load_rows(session, group, stages, stage, application_ids)

    ids = [r.app.id for r in rows]
    by_app: dict[UUID, dict[UUID, CandidateStageProgress]] = {}
    names: dict[UUID, str] = {}
    if ids:
        res = await session.execute(select(CandidateStageProgress).where(CandidateStageProgress.application_id.in_(ids)))
        for p in res.scalars().all():
            by_app.setdefault(p.application_id, {})[p.stage_id] = p
        deciders = {r.progress.decision_by for r in rows} - {None}
        if deciders:
            res = await session.execute(select(OrganizationUser).where(OrganizationUser.id.in_(deciders)))
            names = {u.id: f"{u.first_name} {u.last_name}".strip() for u in res.scalars().all()}

    live = await open_interviews(session, ids) if stage.stage_type == "live_interview" else {}

    items = []
    counts = {"needs_you": 0, "ready": 0, "decided": 0, "not_completed": 0}
    for row in rows:
        p = row.progress
        if p.decision != "undecided":
            counts["decided"] += 1
        elif p.grading_status == "graded":
            counts["ready"] += 1
        elif p.grading_status in ("needs_review", "grading_failed"):
            counts["needs_you"] += 1
        elif p.grading_status == "not_completed":
            counts["not_completed"] += 1
        total, missing = combined_score(stages, by_app.get(row.app.id, {}))
        items.append(
            {
                "application_id": row.app.id,
                "candidate_id": row.person.id,
                "name": row.person.full_name,
                "email": row.person.email,
                "grading_status": p.grading_status,
                "ai_score": p.ai_score,
                "human_score": p.human_score,
                "human_score_reason": p.human_score_reason,
                "effective_score": effective_score(p),
                "pass_mark": mark if p.pass_mark is None else p.pass_mark,
                "verdict": verdict(p, mark),
                "grading_error": p.grading_error,
                "review_reason": review_reason(p),
                "unasked": (p.grading_meta or {}).get("unasked") or [],
                "result_origin": p.result_origin,
                "decision": p.decision,
                "decision_reason": p.decision_reason,
                "decided_by_name": names.get(p.decision_by),
                "decision_at": p.decision_at,
                "sent_at": p.decision_sent_at,
                "can_undo": p.decision != "undecided" and locked_reason(row) is None,
                "extended_until": p.extended_until,
                "combined_score": total,
                "missing_stages": missing,
                "evidence_url": _evidence_url(group, stage.stage_type, p),
                **interview_plan(live.get(row.app.id)),
            }
        )
    items.sort(key=lambda i: (i["effective_score"] is None, -(i["effective_score"] or 0), i["name"].lower()))
    return {"stage": stage.stage_type, "pass_mark": mark, "counts": counts, "items": items}


async def history(session: AsyncSession, group: CandidateGroup, application_id: UUID) -> list[dict]:
    owned = await session.execute(
        select(CandidateApplication.id).where(
            CandidateApplication.id == application_id, CandidateApplication.group_id == group.id
        )
    )
    if not owned.scalars().first():
        raise NotFoundException("Candidate not found in this group")
    res = await session.execute(
        select(ApplicationEvent, OrganizationUser, GroupStageConfig.stage_type)
        .outerjoin(OrganizationUser, OrganizationUser.id == ApplicationEvent.actor_id)
        .outerjoin(GroupStageConfig, GroupStageConfig.stage_id == ApplicationEvent.stage_id)
        .where(
            ApplicationEvent.application_id == application_id,
            ApplicationEvent.organization_id == group.organization_id,
        )
        .order_by(ApplicationEvent.created_at.desc())
    )
    return [
        {
            **{k: getattr(e, k) for k in HistoryItem.model_fields if hasattr(e, k)},
            "stage": stage_type,
            "actor_name": f"{user.first_name} {user.last_name}".strip()
            if user
            else ("Organization admin" if e.actor_type == "person" else None),
        }
        for e, user, stage_type in res.all()
    ]


async def evidence(session: AsyncSession, group: CandidateGroup, stage_name: str, application_id: UUID) -> list[dict]:
    """The answers behind a score, with the feedback saved for each."""
    stages = await group_stages(session, group)
    stage = pick_stage(stages, stage_name)
    p = (await load_rows(session, group, stages, stage, [application_id]))[0].progress
    if p.session_id is None:
        return []
    if stage.stage_type == "assessment":
        res = await session.execute(
            select(CandidateAnswer, CandidateAssignedQuestion.question_snapshot)
            .outerjoin(CandidateAssignedQuestion, CandidateAssignedQuestion.id == CandidateAnswer.assignment_id)
            .where(CandidateAnswer.session_id == p.session_id)
            .order_by(CandidateAnswer.question_order)
        )
        return [
            {
                "question": (snapshot or {}).get("question_text"),
                "answer": a.answer_data,
                "score": a.points_earned,
                "max_score": a.points_max,
                "error": a.answer_data.get("grading_error")
                if a.points_earned is None and isinstance(a.answer_data, dict)
                else None,
            }
            for a, snapshot in res.all()
        ]
    return [
        {
            "question": a.question_text,
            "answer": {"transcript": a.transcript, "video_url": a.video_url, "feedback": a.ai_feedback},
            "score": a.ai_score,
            "max_score": 100,
            "error": (a.ai_feedback or {}).get("error"),
        }
        for a in await latest_answers(session, p.session_id)
    ]


# ── offers ───────────────────────────────────────────────────────────────────

OFFER_DAYS = 7
OPEN_OFFER = ("sent", "pending")  # pending is the old name


def _offer_expiry(offer: Offer) -> datetime:
    return offer.expires_at or offer.offered_at + timedelta(days=OFFER_DAYS)


async def expire_offers(session: AsyncSession, *where) -> int:
    """Close open offers whose time is over."""
    cutoff = now()
    res = await session.execute(
        select(Offer, CandidateApplication)
        .join(CandidateApplication, CandidateApplication.id == Offer.application_id)
        .where(
            Offer.status.in_(OPEN_OFFER),
            func.coalesce(Offer.expires_at, Offer.offered_at + timedelta(days=OFFER_DAYS)) <= cutoff,
            *where,
        )
        .with_for_update(of=Offer)
    )
    rows = res.all()
    for offer, app in rows:
        add_event(session, app, None, "offer", offer.status, "expired")
        offer.status = "expired"
    await session.flush()
    return len(rows)


async def create_offer(session: AsyncSession, user: User, app: CandidateApplication, days: int = OFFER_DAYS) -> Offer:
    await expire_offers(session, Offer.application_id == app.id)
    res = await session.execute(
        select(Offer).where(Offer.application_id == app.id, Offer.status.in_([*OPEN_OFFER, "accepted"]))
    )
    if res.scalars().first():
        raise ResultsError("offer_exists", "Some candidates already have an open or accepted offer.", [app.id])
    offer = Offer(
        application_id=app.id,
        organization_id=app.organization_id,
        position_id=app.position_id,
        status="sent",
        created_by_user_id=person_id(user),
        expires_at=now() + timedelta(days=days),
    )
    session.add(offer)
    add_event(session, app, None, "offer", None, "sent", user=user)
    await session.flush()
    return offer


async def respond_offer(
    session: AsyncSession, candidate: CandidateProfile, offer_id: UUID, accept: bool, reason: str | None = None
) -> Offer:
    res = await session.execute(
        select(Offer, CandidateApplication)
        .join(CandidateApplication, CandidateApplication.id == Offer.application_id)
        .where(Offer.id == offer_id, CandidateApplication.candidate_id == candidate.id)
        .with_for_update(of=Offer)
        .execution_options(populate_existing=True)
    )
    row = res.first()
    if row is None:
        raise NotFoundException("Offer not found")
    offer, app = row
    if offer.status in OPEN_OFFER and _offer_expiry(offer) <= now():
        add_event(session, app, None, "offer", offer.status, "expired")
        offer.status = "expired"
        await session.flush()
    if offer.status not in OPEN_OFFER:
        raise ResultsError("offer_closed", f"This offer is already {offer.status}.", [app.id])
    status = "accepted" if accept else "declined"
    add_event(session, app, None, "offer", offer.status, status, actor="person", reason=_reason(reason))
    offer.status = status
    offer.responded_at = now()
    offer.decline_reason = None if accept else _reason(reason)
    await session.flush()
    return offer


async def mark_hired(session: AsyncSession, user: User, group: CandidateGroup, offer_id: UUID) -> Offer:
    await check_decider(session, user, group)
    res = await session.execute(
        select(Offer, CandidateApplication)
        .join(CandidateApplication, CandidateApplication.id == Offer.application_id)
        .where(Offer.id == offer_id, CandidateApplication.group_id == group.id)
        .with_for_update(of=Offer)
        .execution_options(populate_existing=True)
    )
    row = res.first()
    if row is None:
        raise NotFoundException("Offer not found")
    offer, app = row
    if offer.status != "accepted":
        raise ResultsError("offer_not_accepted", "Only an accepted offer can be marked as hired.", [app.id])
    known = await session.execute(select(Hire.id).where(Hire.application_id == app.id))
    if known.scalars().first():
        return offer
    session.add(
        Hire(
            application_id=app.id,
            organization_id=app.organization_id,
            position_id=app.position_id,
            offer_id=offer.id,
            final_salary=offer.salary_offered,
            salary_currency=offer.salary_currency,
            start_date=offer.start_date,
            hired_by_user_id=person_id(user),
        )
    )
    row_status = app.status
    app.status = "hired"
    session.add(
        PipelineTransition(
            application_id=app.id,
            organization_id=app.organization_id,
            from_status=row_status,
            to_status="hired",
            triggered_by_user_id=person_id(user),
        )
    )
    add_event(session, app, None, "hired", row_status, "hired", user=user)
    await session.flush()
    return offer


async def list_offers(session: AsyncSession, group: CandidateGroup) -> list[dict]:
    res = await session.execute(
        select(Offer, CandidateApplication)
        .join(CandidateApplication, CandidateApplication.id == Offer.application_id)
        .where(CandidateApplication.group_id == group.id, Offer.organization_id == group.organization_id)
        .order_by(Offer.offered_at.desc())
    )
    return [offer_item(offer, app) for offer, app in res.all()]


def offer_state(offer: Offer) -> str:
    if offer.status not in OPEN_OFFER:
        return offer.status
    return "expired" if _offer_expiry(offer) <= now() else "sent"


def offer_item(offer: Offer, app: CandidateApplication) -> dict:
    return {
        "id": offer.id,
        "application_id": offer.application_id,
        "status": offer_state(offer),
        "expires_at": _offer_expiry(offer),
        "responded_at": offer.responded_at,
        "hired": app.status == "hired",
    }


# ── what the candidate sees ──────────────────────────────────────────────────


async def candidate_outcomes(session: AsyncSession, candidate: CandidateProfile) -> list[dict]:
    """One line per application. Nothing here shows a decision before it was sent."""
    res = await session.execute(
        select(CandidateApplication, Position)
        .join(Position, Position.id == CandidateApplication.position_id)
        .where(
            CandidateApplication.candidate_id == candidate.id,
            CandidateApplication.is_deleted == False,  # noqa: E712
        )
        .order_by(CandidateApplication.applied_at.desc())
    )
    return [await _outcome(session, app, position) for app, position in res.all()]


async def _outcome(session: AsyncSession, app: CandidateApplication, position: Position) -> dict:
    out = {"position_title": position.job_title, "stage": "Application", "updated_at": app.applied_at}
    offer = (
        (await session.execute(select(Offer).where(Offer.application_id == app.id).order_by(Offer.offered_at.desc()).limit(1)))
        .scalars()
        .first()
    )
    if offer is not None:
        state = offer_state(offer)
        steps = {
            "sent": "Accept or decline the offer",
            "accepted": "We will contact you with the details",
            "expired": "The offer has expired",
            "declined": "You declined this offer",
        }
        return {
            **out,
            "stage": "Offer",
            "state": "offer",
            "updated_at": offer.responded_at or offer.offered_at,
            "next_step": steps.get(state),
            "offer_id": offer.id,
            "offer_status": state,
            "expires_at": _offer_expiry(offer),
        }

    res = await session.execute(
        select(CandidateStageProgress, GroupStageConfig)
        .join(GroupStageConfig, GroupStageConfig.stage_id == CandidateStageProgress.stage_id)
        .where(CandidateStageProgress.application_id == app.id, GroupStageConfig.group_id == app.group_id)
        .order_by(GroupStageConfig.stage_order.desc())
    )
    for p, stage in res.all():
        out["stage"] = stage_title(stage.stage_type)
        if p.decision_sent_at is not None and p.decision in ("advanced", "rejected"):
            advanced = p.decision == "advanced"
            return {
                **out,
                "state": "next_stage" if advanced else "not_selected",
                "updated_at": p.decision_sent_at,
                "next_step": "We will contact you about the next step" if advanced else None,
            }
        running = stage.state == "active" or (p.extended_until is not None and p.extended_until > now())
        if p.status in ("unlocked", "in_progress"):
            if not running:
                continue  # not open yet, so do not hint at it
            live = await open_interviews(session, [app.id]) if stage.stage_type == "live_interview" else {}
            return {
                **out,
                **interview_plan(live.get(app.id)),
                "state": "next_stage",
                "updated_at": p.started_at or p.unlocked_at,
                "next_step": f"Complete the {stage_title(stage.stage_type)}",
            }
        if p.status == "completed":
            return {**out, "state": "under_review", "updated_at": p.completed_at or p.started_at or p.unlocked_at}
    return {**out, "stage": "Application", "state": "submitted"}
