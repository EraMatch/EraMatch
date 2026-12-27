"""
Analytics screens. Recruiters see their positions, admins their organization.
"""
from datetime import date
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Query

from app.api.deps import DbSession, RecruiterUser
from app.services.analytics import AnalyticsService

router = APIRouter(prefix="/analytics", tags=["Analytics"])

View = Literal["today", "position", "admin", "ai-quality"]


@router.get("/positions")
async def list_positions(session: DbSession, current_user: RecruiterUser):
    positions = await AnalyticsService(session, current_user).positions()
    return [{"id": str(p["id"]), "title": p["title"], "status": p["status"]} for p in positions]


@router.get("/people")
async def get_people(
    session: DbSession,
    current_user: RecruiterUser,
    view: View,
    key: str,
    position_id: UUID | None = None,
    date_from: date | None = Query(default=None, alias="from"),
    date_to: date | None = Query(default=None, alias="to"),
):
    service = AnalyticsService(session, current_user)
    return await service.people(view, key, position_id=position_id, date_from=date_from, date_to=date_to)


@router.get("/{view}")
async def get_view(
    view: View,
    session: DbSession,
    current_user: RecruiterUser,
    position_id: UUID | None = None,
    date_from: date | None = Query(default=None, alias="from"),
    date_to: date | None = Query(default=None, alias="to"),
):
    service = AnalyticsService(session, current_user)
    return await service.view(view, position_id=position_id, date_from=date_from, date_to=date_to)
