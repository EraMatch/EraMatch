"""
Edits to an approved position.

The proposed values live on the approval request. The position itself, which is
what candidates see, changes only when the edit passes review.
"""
from typing import Any
from uuid import UUID

from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.models import ApprovalRequest, Position

APPROVED_STATUSES = {"open", "on hold", "closed"}
OPEN_REQUEST_STATUSES = ("pending", "technical_review")
VERSIONED_FIELDS = (
    "job_title", "job_description", "required_skills", "experience_level", "work_type",
    "salary_min", "salary_max", "employment_type", "location_type", "location_data",
    "years_of_experience", "education_level", "benefits",
)


def _blank(value: Any) -> bool:
    if isinstance(value, dict):
        return all(_blank(v) for v in value.values())
    return value in (None, "", [])


def changed_fields(position: Position, update: dict) -> dict:
    """The versioned values in an update that differ from the approved ones."""
    changes = {}
    for field in VERSIONED_FIELDS:
        if field not in update:
            continue
        old, new = getattr(position, field), update[field]
        if field.startswith("salary") and old is not None:
            old = float(old)
        if old != new and not (_blank(old) and _blank(new)):
            changes[field] = new
    return changes


def proposed(position: Position, changes: dict) -> dict:
    """The position as it would look with the changes."""
    data = {field: getattr(position, field) for field in VERSIONED_FIELDS}
    data.update(changes)
    for field in ("salary_min", "salary_max"):
        data[field] = None if data[field] is None else float(data[field])
    return {"project_id": str(position.project_id), **data}


def is_edit(request: ApprovalRequest) -> bool:
    return bool(isinstance(request.data, dict) and request.data.get("is_edit"))


async def open_edit(session: AsyncSession, position: Position) -> ApprovalRequest | None:
    result = await session.execute(
        select(ApprovalRequest).where(
            ApprovalRequest.organization_id == position.organization_id,
            ApprovalRequest.entity_id == position.id,
            ApprovalRequest.request_type == "position",
            ApprovalRequest.status.in_(OPEN_REQUEST_STATUSES),
        )
    )
    return next((r for r in result.scalars().all() if is_edit(r)), None)


def apply_edit(position: Position, request: ApprovalRequest) -> set[str]:
    changes = request.data.get("changes") or {}
    for field, value in changes.items():
        if field in VERSIONED_FIELDS:
            setattr(position, field, value)
    return set(changes)


JD_FIELDS = {"job_title", "job_description", "required_skills", "years_of_experience"}
