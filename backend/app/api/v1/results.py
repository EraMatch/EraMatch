"""Candidate results: one place to read scores, decide, undo and send."""
from collections.abc import AsyncGenerator
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query

from app.api.deps import CurrentCandidate, DbSession, RecruiterUser
from app.schemas.results import (
    CandidateOutcome,
    ChangeResponse,
    ClosePerson,
    CloseRequest,
    CloseResponse,
    DecisionRequest,
    EvidenceItem,
    ExtendRequest,
    HistoryResponse,
    OfferRespondRequest,
    OfferResponse,
    PassMarkRequest,
    PassMarkResponse,
    ResultsResponse,
    ScoreRequest,
    StageApplications,
    WeightsRequest,
)
from app.services import results
from app.services.group import GroupService


async def rules_as_422() -> AsyncGenerator[None, None]:
    try:
        yield
    except results.ResultsError as error:
        raise HTTPException(
            status_code=422,
            detail={
                "code": error.code,
                "message": error.message,
                "application_ids": [str(i) for i in error.application_ids],
            },
        )


router = APIRouter(tags=["Results"], dependencies=[Depends(rules_as_422)])
BASE = "/recruiter/groups/{group_id}/results"


async def _group(group_id: UUID, session, user):
    return await GroupService(session, user)._get_group(group_id)


async def _changed(session, group, stage: str, ids: list[UUID], changed: int) -> dict:
    data = await results.list_results(session, group, stage, ids)
    return {"changed": changed, "items": data["items"]}


async def run_grading(stage_type: str, session_id: UUID) -> None:
    if stage_type == "assessment":
        from app.api.v1.candidate_assessment import _background_grade_session

        await _background_grade_session(session_id)
    elif stage_type == "live_interview":
        from app.services.live_interview.judge import run_judge_pipeline

        await run_judge_pipeline(str(session_id))
    else:
        from app.api.v1.candidate_interview import regrade_interview_session

        await regrade_interview_session(session_id)


@router.get(BASE, response_model=ResultsResponse)
async def get_results(group_id: UUID, session: DbSession, user: RecruiterUser, stage: str = Query(...)):
    group = await _group(group_id, session, user)
    config = results.pick_stage(await results.group_stages(session, group), stage)
    if await results.expire_extensions(session, group, config):
        await session.commit()
    return await results.list_results(session, group, stage)


@router.post(f"{BASE}/decisions", response_model=ChangeResponse)
async def decide(group_id: UUID, body: DecisionRequest, session: DbSession, user: RecruiterUser):
    group = await _group(group_id, session, user)
    ids = body.application_ids
    changed = await results.decide(session, user, group, body.stage, ids, body.decision, body.reason)
    await session.commit()
    return await _changed(session, group, body.stage, ids, changed)


@router.post(f"{BASE}/undo", response_model=ChangeResponse)
async def undo(group_id: UUID, body: StageApplications, session: DbSession, user: RecruiterUser):
    group = await _group(group_id, session, user)
    changed = await results.undo(session, user, group, body.stage, body.application_ids)
    await session.commit()
    return await _changed(session, group, body.stage, body.application_ids, changed)


@router.post(f"{BASE}/send", response_model=ChangeResponse)
async def send(
    group_id: UUID, body: StageApplications, session: DbSession, user: RecruiterUser, background: BackgroundTasks
):
    group = await _group(group_id, session, user)
    changed, mails = await results.send_outcomes(session, user, group, body.stage, body.application_ids)
    await session.commit()
    background.add_task(results.deliver, mails)
    return await _changed(session, group, body.stage, body.application_ids, changed)


@router.post(f"{BASE}/score", response_model=ChangeResponse)
async def score(group_id: UUID, body: ScoreRequest, session: DbSession, user: RecruiterUser):
    group = await _group(group_id, session, user)
    await results.override_score(session, user, group, body.stage, body.application_id, body.score, body.reason)
    await session.commit()
    return await _changed(session, group, body.stage, [body.application_id], 1)


@router.post(f"{BASE}/retry", response_model=ChangeResponse)
async def retry(
    group_id: UUID, body: StageApplications, session: DbSession, user: RecruiterUser, background: BackgroundTasks
):
    group = await _group(group_id, session, user)
    jobs = await results.retry(session, user, group, body.stage, body.application_ids)
    await session.commit()
    for stage_type, session_id in jobs:
        background.add_task(run_grading, stage_type, session_id)
    return await _changed(session, group, body.stage, body.application_ids, len(jobs))


@router.post(f"{BASE}/close", response_model=CloseResponse)
async def close(group_id: UUID, body: CloseRequest, session: DbSession, user: RecruiterUser):
    group = await _group(group_id, session, user)
    rows, grading = await results.close_stage(session, user, group, body.stage, body.preview)
    people = [ClosePerson(application_id=r.app.id, name=r.person.full_name) for r in rows]
    if not body.preview:
        await session.commit()
    return CloseResponse(
        stage=results.normalize_stage(body.stage), preview=body.preview, unfinished=people, still_grading=grading
    )


@router.post(f"{BASE}/extend", response_model=ChangeResponse)
async def extend(group_id: UUID, body: ExtendRequest, session: DbSession, user: RecruiterUser):
    group = await _group(group_id, session, user)
    changed = await results.extend(session, user, group, body.stage, body.application_ids, body.hours)
    await session.commit()
    return await _changed(session, group, body.stage, body.application_ids, changed)


@router.put(f"{BASE}/pass-mark", response_model=PassMarkResponse)
async def pass_mark(group_id: UUID, body: PassMarkRequest, session: DbSession, user: RecruiterUser):
    group = await _group(group_id, session, user)
    value = await results.set_pass_mark(session, user, group, body.stage, body.value)
    await session.commit()
    return PassMarkResponse(stage=results.normalize_stage(body.stage), pass_mark=value)


@router.put(f"{BASE}/weights")
async def weights(group_id: UUID, body: WeightsRequest, session: DbSession, user: RecruiterUser) -> dict[str, float]:
    group = await _group(group_id, session, user)
    saved = await results.set_weights(session, user, group, body.weights)
    await session.commit()
    return saved


@router.get(f"{BASE}/history/{{application_id}}", response_model=HistoryResponse)
async def history(group_id: UUID, application_id: UUID, session: DbSession, user: RecruiterUser):
    return {"items": await results.history(session, await _group(group_id, session, user), application_id)}


@router.get(f"{BASE}/evidence/{{application_id}}", response_model=list[EvidenceItem])
async def evidence(
    group_id: UUID, application_id: UUID, session: DbSession, user: RecruiterUser, stage: str = Query(...)
):
    return await results.evidence(session, await _group(group_id, session, user), stage, application_id)


# ── offers ───────────────────────────────────────────────────────────────────


@router.get("/recruiter/groups/{group_id}/offers", response_model=list[OfferResponse])
async def offers(group_id: UUID, session: DbSession, user: RecruiterUser):
    return await results.list_offers(session, await _group(group_id, session, user))


@router.post("/recruiter/groups/{group_id}/offers/{offer_id}/hired", response_model=OfferResponse)
async def hired(group_id: UUID, offer_id: UUID, session: DbSession, user: RecruiterUser):
    group = await _group(group_id, session, user)
    await results.mark_hired(session, user, group, offer_id)
    await session.commit()
    return next(o for o in await results.list_offers(session, group) if o["id"] == offer_id)


# ── candidate ────────────────────────────────────────────────────────────────


@router.get("/candidate/outcomes", response_model=list[CandidateOutcome])
async def outcomes(session: DbSession, candidate: CurrentCandidate):
    return await results.candidate_outcomes(session, candidate)


@router.post("/candidate/offers/{offer_id}/respond", response_model=CandidateOutcome)
async def respond(offer_id: UUID, body: OfferRespondRequest, session: DbSession, candidate: CurrentCandidate):
    try:
        await results.respond_offer(session, candidate, offer_id, body.accept, body.reason)
    finally:
        # an offer found expired stays expired, also when the answer is refused
        await session.commit()
    return next(o for o in await results.candidate_outcomes(session, candidate) if o.get("offer_id") == offer_id)
