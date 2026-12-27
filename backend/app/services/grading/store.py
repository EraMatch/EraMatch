"""approved check sets. a set belongs to one organization and one question text."""
import hashlib

from sqlmodel import select

from app.models import GradingCheckSet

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


async def approved_checks(session, organization_id, question_text: str) -> GradingCheckSet | None:
    query = versions_query(organization_id, question_text).where(GradingCheckSet.status == "approved")
    return (await session.execute(query.limit(1))).scalars().first()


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
