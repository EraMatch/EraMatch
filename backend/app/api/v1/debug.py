"""
Debug endpoints for developer monitoring.

Only available when DEBUG is on, to organization admins, for their own organization.
"""
import json
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.api.deps import AdminUser, DbSession, require_admin
from app.core.config import settings
from app.models import InterviewResponse, OngoingInterview


def require_debug() -> None:
    if not settings.DEBUG:
        raise HTTPException(status_code=404, detail="Not Found")


router = APIRouter(
    prefix="/debug",
    tags=["Debug"],
    dependencies=[Depends(require_debug), Depends(require_admin)],
)

DEBUG_LOG_PATH = Path("logs/video_processing_debug.json")


def _read_logs() -> list[dict]:
    if not DEBUG_LOG_PATH.exists():
        return []
    try:
        return json.loads(DEBUG_LOG_PATH.read_text() or "[]")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error reading logs: {str(e)}")


def _response_id(log: dict) -> str:
    return str(log.get("data", {}).get("response_id") or "")


async def _own_response_ids(session: AsyncSession, organization_id: UUID) -> set[str]:
    result = await session.execute(
        select(InterviewResponse.response_id)
        .join(OngoingInterview, InterviewResponse.session_id == OngoingInterview.session_id)
        .where(OngoingInterview.organization_id == organization_id)
    )
    return {str(row) for row in result.scalars().all()}


@router.get("/video-processing")
async def get_video_processing_logs(session: DbSession, current_user: AdminUser, limit: int = 20):
    """Recent transcription and evaluation logs."""
    own = await _own_response_ids(session, current_user.organization_id)
    logs = [log for log in _read_logs() if _response_id(log) in own]
    return {"logs": logs[-limit:], "total": len(logs)}


@router.get("/video-processing/{response_id}")
async def get_response_logs(response_id: str, session: DbSession, current_user: AdminUser):
    """Processing logs for one response."""
    if response_id not in await _own_response_ids(session, current_user.organization_id):
        raise HTTPException(status_code=404, detail="Response not found")
    return {
        "response_id": response_id,
        "logs": [log for log in _read_logs() if _response_id(log) == response_id],
    }


@router.delete("/video-processing")
async def clear_logs(session: DbSession, current_user: AdminUser):
    """Clear this organization's processing logs."""
    own = await _own_response_ids(session, current_user.organization_id)
    if DEBUG_LOG_PATH.exists():
        kept = [log for log in _read_logs() if _response_id(log) not in own]
        DEBUG_LOG_PATH.write_text(json.dumps(kept))
    return {"message": "Logs cleared"}
