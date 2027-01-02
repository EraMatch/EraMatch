"""approved check sets. a set belongs to one organization and one question text."""
import hashlib
from datetime import datetime

from sqlmodel import select

from app.models import GradingCheckSet, OrganizationUser
from app.services.grading.engine import validate_checks

CHECKS_SCHEMA = {
    "type": "object",
    "required": ["checks"],
    "properties": {
        "checks": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["text", "weight"],
                "properties": {"text": {"type": "string"}, "weight": {"type": "number"}},
            },
        }
    },
}


def question_hash(question_text: str) -> str:
    """editing the question text means its checks need approval again."""
    return hashlib.sha256(" ".join(question_text.split()).encode()).hexdigest()


def versions_query(organization_id, question_text: str):
    return (
        select(GradingCheckSet)
        .where(
            GradingCheckSet.organization_id == organization_id,
            GradingCheckSet.question_hash == question_hash(question_text),
        )
        .order_by(GradingCheckSet.version.desc())
    )


def named_query(organization_id, *where):
    """check sets with the approver, newest version first."""
    return (
        select(GradingCheckSet, OrganizationUser.first_name, OrganizationUser.last_name)
        .outerjoin(
            OrganizationUser,
            (OrganizationUser.id == GradingCheckSet.approved_by_user_id)
            & (OrganizationUser.organization_id == organization_id),
        )
        .where(GradingCheckSet.organization_id == organization_id, *where)
        .order_by(GradingCheckSet.version.desc())
    )


async def named(session, organization_id, *where) -> list[dict]:
    rows = (await session.execute(named_query(organization_id, *where))).all()
    return [
        {**row.model_dump(), "approved_by_name": " ".join(n for n in (first, last) if n) or None}
        for row, first, last in rows
    ]


async def statuses(session, organization_id, questions: list[dict]) -> list[dict]:
    """each question with the set that grades it, else its newest draft."""
    hashes = [question_hash(q["question_text"]) for q in questions]
    versions: dict[str, list] = {}
    for row in await named(session, organization_id, GradingCheckSet.question_hash.in_(hashes)):
        versions.setdefault(row["question_hash"], []).append(row)

    keys = ("check_set_id", "version", "status", "approved_at", "approved_by_name")
    result = []
    for question, key in zip(questions, hashes):
        rows = versions.get(key, [])
        used = next((r for r in rows if r["status"] == "approved"), rows[0] if rows else {})
        draft = rows[0] if rows and rows[0]["status"] == "draft" else {}
        result.append({
            **question,
            **{k: used.get(k) for k in keys},
            "draft_check_set_id": draft.get("check_set_id"),
        })
    return result


async def approved_checks(session, organization_id, question_text: str) -> GradingCheckSet | None:
    query = versions_query(organization_id, question_text).where(GradingCheckSet.status == "approved")
    return (await session.execute(query.limit(1))).scalars().first()


async def approve(session, organization_id, question_text: str, checks: list, approver_id) -> None:
    """save checks as the approved version, unless they already are. the caller commits."""
    checks = validate_checks(checks)
    latest = (await session.execute(versions_query(organization_id, question_text).limit(1))).scalars().first()
    if latest and latest.status == "approved" and latest.checks == checks:
        return
    session.add(
        GradingCheckSet(
            organization_id=organization_id,
            question_hash=question_hash(question_text),
            question_text=question_text,
            version=latest.version + 1 if latest else 1,
            status="approved",
            checks=checks,
            created_by_user_id=approver_id,
            approved_by_user_id=approver_id,
            approved_at=datetime.utcnow(),
        )
    )


def generation_messages(question_text: str, rubric: str | None, reference: str | None) -> list[dict]:
    return [
        {
            "role": "system",
            "content": (
                "Turn a grading rubric into 4 to 8 yes/no checks. Each check tests one thing "
                "that can be shown by quoting the answer. Give each a weight from 1 to 5. "
                'Reply as JSON: {"checks": [{"text": "...", "weight": 3}]}'
            ),
        },
        {
            "role": "user",
            "content": (
                f"Question:\n{question_text}\n\nRubric:\n{rubric or 'none'}\n\n"
                f"Reference answer:\n{reference or 'none'}"
            ),
        },
    ]
