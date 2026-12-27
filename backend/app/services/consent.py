"""recording consent and per organization data retention"""

import logging
import os
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import func
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.models import (
    AIInterviewTurn,
    CandidateProfile,
    ConsentRecord,
    InterviewResponse,
    LiveInterviewSession,
    LiV2Session,
    OngoingAssessment,
    OngoingInterview,
    ProctoringFlag,
    RetentionPolicy,
)

logger = logging.getLogger(__name__)

# bump the version whenever the text changes so people are asked again
CONSENT_VERSION = "2026-12"
CONSENT_TEXT = [
    "Your camera, microphone and screen may be recorded while you take this stage.",
    "Recordings, transcripts and monitoring events are used to assess your application and check test integrity.",
    "AI helps grade answers. People make the hiring decision.",
    "You can decline. The stage cannot be taken without consent, so contact the recruiter who invited you.",
]


async def get_consent(session: AsyncSession, candidate_id: UUID) -> ConsentRecord | None:
    result = await session.execute(
        select(ConsentRecord)
        .where(ConsentRecord.candidate_id == candidate_id, ConsentRecord.version == CONSENT_VERSION)
        .order_by(ConsentRecord.accepted_at)
        .limit(1)
    )
    return result.scalars().first()


async def give_consent(session: AsyncSession, candidate: CandidateProfile) -> ConsentRecord:
    record = await get_consent(session, candidate.candidate_id)
    if record:
        return record
    record = ConsentRecord(
        candidate_id=candidate.candidate_id,
        organization_id=candidate.organization_id,
        version=CONSENT_VERSION,
    )
    session.add(record)
    await session.commit()
    return record


def delete_file(url: str | None, root: str | None = None) -> bool:
    """true when nothing is left on disk for this url"""
    if not url:
        return True
    static = os.path.realpath(os.path.join(root or os.getcwd(), "static"))
    marker = url.find("/static/")
    if marker == -1:
        return False  # stored elsewhere, we cannot remove it from here
    path = os.path.realpath(os.path.join(static, url[marker + len("/static/"):]))
    if not path.startswith(static + os.sep):
        return False
    try:
        os.remove(path)
    except FileNotFoundError:
        pass
    except OSError:
        logger.exception("retention could not delete a file")
        return False
    return True


async def purge_expired(
    session: AsyncSession,
    organization_id: UUID,
    days: int,
    dry_run: bool = True,
    now: datetime | None = None,
    root: str | None = None,
) -> dict:
    """remove recordings, transcripts and monitoring data older than `days`.

    scores, decisions, written answers, cvs and consent records are kept.
    """
    cutoff = (now or datetime.utcnow()) - timedelta(days=days)
    report = {"dry_run": dry_run, "rows": 0, "files": 0, "failed_files": 0}

    def remove(url: str | None) -> bool:
        if not url:
            return True
        report["files"] += 1
        if dry_run or delete_file(url, root):
            return True
        report["files"] -= 1
        report["failed_files"] += 1
        return False

    async def rows(statement):
        return (await session.execute(statement)).scalars().all()

    async def clear(model, age, columns: list[str]):
        for row in await rows(select(model).where(model.organization_id == organization_id, age < cutoff)):
            changed = False
            for column in columns:
                value = getattr(row, column)
                if value is None:
                    continue
                if column.endswith("_url") and not remove(value):
                    continue
                changed = True
                if not dry_run:
                    setattr(row, column, None)
            if changed:
                report["rows"] += 1
                if not dry_run:
                    session.add(row)

    async def drop(statement, columns: list[str]):
        for row in await rows(statement):
            # keep the row if a file survives so the next run can retry it
            removed = [remove(getattr(row, column)) for column in columns]
            if all(removed):
                report["rows"] += 1
                if not dry_run:
                    await session.delete(row)

    interview_age = func.coalesce(OngoingInterview.completed_at, OngoingInterview.started_at)
    expired_interviews = select(OngoingInterview.session_id).where(
        OngoingInterview.organization_id == organization_id, interview_age < cutoff
    )
    await drop(
        select(InterviewResponse).where(InterviewResponse.session_id.in_(expired_interviews)),
        ["video_url", "video_compressed_url", "audio_url"],
    )
    await drop(
        select(AIInterviewTurn).where(AIInterviewTurn.session_id.in_(expired_interviews)),
        ["audio_url"],
    )
    await drop(
        select(ProctoringFlag).where(
            ProctoringFlag.organization_id == organization_id, ProctoringFlag.created_at < cutoff
        ),
        ["screenshot_url"],
    )
    await clear(OngoingInterview, interview_age, ["recording_url"])
    await clear(
        OngoingAssessment,
        func.coalesce(OngoingAssessment.submitted_at, OngoingAssessment.started_at),
        [
            "recording_url",
            "webcam_recording_url",
            "screen_recording_compressed_url",
            "webcam_recording_compressed_url",
        ],
    )
    await clear(
        LiveInterviewSession,
        func.coalesce(LiveInterviewSession.ended_at, LiveInterviewSession.scheduled_at),
        ["recording_url", "transcript"],
    )
    await clear(
        LiV2Session,
        func.coalesce(LiV2Session.ended_at, LiV2Session.started_at),
        ["recording_url", "transcript"],
    )
    if not dry_run:
        await session.commit()
    return report


async def run_retention(session: AsyncSession, dry_run: bool = False) -> list[dict]:
    """purge every organization whose admin turned retention on"""
    policies = (
        await session.execute(select(RetentionPolicy).where(RetentionPolicy.enabled == True))  # noqa: E712
    ).scalars().all()
    targets = [(p.organization_id, p.days) for p in policies]
    return [
        {"organization_id": str(org), **await purge_expired(session, org, days, dry_run)}
        for org, days in targets
    ]
