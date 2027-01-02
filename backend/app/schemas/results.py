"""Request and response shapes for candidate results."""
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

Decision = Literal["undecided", "advanced", "held", "rejected"]
Verdict = Literal["not_graded", "meets", "below"]


class ResultItem(BaseModel):
    application_id: UUID
    candidate_id: UUID
    name: str
    email: str
    grading_status: str
    ai_score: float | None = None
    human_score: float | None = None
    human_score_reason: str | None = None
    effective_score: float | None = None
    pass_mark: float
    verdict: Verdict
    grading_error: str | None = None
    review_reason: str | None = None
    unasked: list[str] = Field(default_factory=list)
    result_origin: str | None = None
    decision: Decision
    decision_reason: str | None = None
    decided_by_name: str | None = None
    decision_at: datetime | None = None
    sent_at: datetime | None = None
    can_undo: bool
    extended_until: datetime | None = None
    combined_score: float | None = None
    missing_stages: list[str] = Field(default_factory=list)
    evidence_url: str | None = None
    interview_at: datetime | None = None
    interview_time_zone: str | None = None
    interview_minutes: int | None = None
    meeting_link: str | None = None


class ResultCounts(BaseModel):
    needs_you: int = 0
    ready: int = 0
    decided: int = 0
    not_completed: int = 0


class ResultsResponse(BaseModel):
    stage: str
    pass_mark: float
    counts: ResultCounts
    items: list[ResultItem]


class ChangeResponse(BaseModel):
    changed: int
    items: list[ResultItem]


class StageApplications(BaseModel):
    stage: str
    application_ids: list[UUID] = Field(min_length=1)


class DecisionRequest(StageApplications):
    decision: Literal["advanced", "held", "rejected"]
    reason: str | None = None


class ScoreRequest(BaseModel):
    stage: str
    application_id: UUID
    # range and reason are checked in the service, so the error has a code
    score: float
    reason: str | None = None


class ExtendRequest(StageApplications):
    hours: int = Field(gt=0, le=24 * 30)


class CloseRequest(BaseModel):
    stage: str
    preview: bool = True


class ClosePerson(BaseModel):
    application_id: UUID
    name: str


class CloseResponse(BaseModel):
    stage: str
    preview: bool
    unfinished: list[ClosePerson]
    still_grading: int = 0


class PassMarkRequest(BaseModel):
    stage: str
    value: float = Field(ge=0, le=100)


class PassMarkResponse(BaseModel):
    stage: str
    pass_mark: float


class HistoryItem(BaseModel):
    id: UUID
    application_id: UUID
    stage_id: UUID | None = None
    actor_id: UUID | None = None
    type: str
    stage: str | None = None
    from_value: str | None = None
    to_value: str | None = None
    reason: str | None = None
    actor_name: str | None = None
    actor_type: str
    created_at: datetime


class HistoryResponse(BaseModel):
    items: list[HistoryItem]


class CandidateOutcome(BaseModel):
    position_title: str
    stage: str
    state: Literal["submitted", "under_review", "next_stage", "not_selected", "offer"]
    updated_at: datetime | None = None
    next_step: str | None = None
    offer_id: UUID | None = None
    offer_status: str | None = None
    expires_at: datetime | None = None
    interview_at: datetime | None = None
    interview_time_zone: str | None = None
    interview_minutes: int | None = None
    meeting_link: str | None = None


class OfferRespondRequest(BaseModel):
    accept: bool
    reason: str | None = None


class OfferResponse(BaseModel):
    id: UUID
    application_id: UUID
    status: Literal["sent", "accepted", "declined", "expired"]
    expires_at: datetime | None = None
    responded_at: datetime | None = None
    hired: bool = False


class EvidenceItem(BaseModel):
    question: str | None = None
    answer: dict | list | str | None = None
    score: float | None = None
    max_score: float | None = None
    error: str | None = None


class WeightsRequest(BaseModel):
    weights: dict[str, float]
