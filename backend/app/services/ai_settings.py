"""Per organization AI settings with history."""
from datetime import datetime
from typing import get_args
from uuid import UUID

import httpx
from fastapi import HTTPException
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.core.ai_service import ai_service_headers
from app.core.config import settings
from app.models import AISetting, AISettingChange, Organization
from app.schemas.ai_settings import AISettings, OcrEngine, Provider, SttEngine, Task

SECTIONS = ("models", "limits", "ocr", "speech")
OPTIONS = {
    "tasks": list(get_args(Task)),
    "providers": list(get_args(Provider)),
    "ocr_engines": list(get_args(OcrEngine)),
    "stt_engines": list(get_args(SttEngine)),
}


def dump(value: AISettings) -> dict:
    return value.model_dump(exclude_none=True)


async def load(session: AsyncSession, organization_id: UUID) -> dict:
    result = await session.execute(select(AISetting).where(AISetting.organization_id == organization_id))
    stored = {row.key: row.value for row in result.scalars().all()}
    return {section: stored.get(section, {}) for section in SECTIONS}


async def history(session: AsyncSession, organization_id: UUID, limit: int = 50) -> list[AISettingChange]:
    result = await session.execute(
        select(AISettingChange)
        .where(AISettingChange.organization_id == organization_id)
        .order_by(AISettingChange.updated_at.desc())
        .limit(limit)
    )
    return list(result.scalars().all())


async def current_version(session: AsyncSession, organization_id: UUID) -> str | None:
    latest = await history(session, organization_id, limit=1)
    return str(latest[0].id) if latest else None


async def lock(session: AsyncSession, organization_id: UUID) -> None:
    """One change at a time per organization."""
    await session.execute(
        select(Organization.id).where(Organization.id == organization_id).with_for_update()
    )


def diff(before: dict, after: dict, path: str = "") -> list[dict]:
    changes = []
    for key in sorted(set(before) | set(after)):
        old, new, name = before.get(key), after.get(key), f"{path}{key}"
        if isinstance(old, dict) or isinstance(new, dict):
            changes += diff(old or {}, new or {}, f"{name}.")
        elif old != new:
            changes.append({"path": name, "before": old, "after": new})
    return changes


def model_slots(values: dict) -> dict[str, tuple[str, str]]:
    found = {}
    for task, choice in values.get("models", {}).items():
        found[task] = (choice["provider"], choice["model"])
        if fallback := choice.get("fallback"):
            found[f"{task}.fallback"] = (fallback["provider"], fallback["model"])
    return found


def models_to_test(before: dict, after: dict) -> set[tuple[str, str]]:
    """Every provider and model pair that would start being used."""
    old = model_slots(before)
    return {pair for slot, pair in model_slots(after).items() if old.get(slot) != pair}


async def served_models() -> set[str] | None:
    """NVIDIA models served now, or None when the list cannot be read."""
    try:
        result = await _ai_service("GET", "/model-test/served")
    except (httpx.HTTPError, ValueError):
        return None
    names = result.get("nvidia")
    return set(names) if isinstance(names, list) and names else None


def not_served(values: dict, served: set[str] | None) -> list[str]:
    """Slots that use an NVIDIA model missing from the list."""
    if served is None:
        return []
    return [
        slot for slot, (provider, model) in model_slots(values).items()
        if provider == "nvidia" and model not in served
    ]


UNCHECKED_WARNING = "The NVIDIA model list could not be read, so model names were not checked against it."


async def check_served(before: dict, after: dict) -> list[str]:
    """Refuse newly chosen NVIDIA models that are not served. Returns warnings."""
    new = {model for provider, model in models_to_test(before, after) if provider == "nvidia"}
    if not new:
        return []
    served = await served_models()
    if served is None:
        return [UNCHECKED_WARNING]
    if missing := sorted(new - served):
        raise HTTPException(
            status_code=422,
            detail=f"NVIDIA does not serve {', '.join(missing)}. Choose a model from its current list.",
        )
    return []


async def _ai_service(method: str, path: str, **kwargs) -> dict:
    async with httpx.AsyncClient(timeout=60.0) as client:
        response = await client.request(
            method, f"{settings.AI_SERVICE_URL}{path}", headers=ai_service_headers(), **kwargs
        )
    response.raise_for_status()
    return response.json()


async def test_model(provider: str, model: str) -> dict:
    """A test that cannot run counts as failed."""
    try:
        result = await _ai_service("POST", "/model-test", json={"provider": provider, "model": model})
    except (httpx.HTTPError, ValueError):
        return {"ok": False, "message": "The AI service could not run the test"}
    return {"ok": result.get("ok") is True, "message": str(result.get("message", ""))[:300]}


async def default_models() -> dict:
    """what each task runs on when nothing is chosen. empty when unknown"""
    try:
        result = await _ai_service("GET", "/model-test/defaults")
    except (httpx.HTTPError, ValueError):
        return {}
    return {t: str(result[t])[:120] for t in OPTIONS["tasks"] if result.get(t)}


async def key_status() -> dict:
    """Whether each provider key is set. None means unknown. Values never leave ai-service."""
    try:
        result = await _ai_service("GET", "/model-test/keys")
    except (httpx.HTTPError, ValueError):
        result = {}
    return {p: result[p] if isinstance(result.get(p), bool) else None for p in OPTIONS["providers"]}


async def save(
    session: AsyncSession, organization_id: UUID, user_id: UUID, new: dict, action: str
) -> AISettingChange:
    before = await load(session, organization_id)
    for section in SECTIONS:
        row = await session.get(AISetting, (organization_id, section))
        if not new.get(section):
            if row:
                await session.delete(row)
            continue
        row = row or AISetting(organization_id=organization_id, key=section)
        row.value, row.updated_by, row.updated_at = new[section], user_id, datetime.utcnow()
        session.add(row)
    change = AISettingChange(
        organization_id=organization_id,
        action=action,
        before=before,
        after={section: new.get(section, {}) for section in SECTIONS},
        updated_by=user_id,
    )
    session.add(change)
    await session.commit()
    return change
