"""calls to the ai service for bank questions."""

import httpx

from app.core.ai_service import ai_service_headers
from app.core.config import settings


class QuestionAIError(Exception):
    pass


def _post(path: str, payload: dict, organization_id) -> dict:
    try:
        response = httpx.post(
            f"{settings.AI_SERVICE_URL}/question-import/bank/{path}",
            json=payload,
            headers={**ai_service_headers(), "X-Organization-Id": str(organization_id)},
            timeout=180.0,
        )
        response.raise_for_status()
        return response.json()
    except httpx.HTTPStatusError as exc:
        try:
            detail = exc.response.json().get("detail")
        except ValueError:
            detail = None
        raise QuestionAIError(detail or f"AI service answered {exc.response.status_code}") from exc
    except (httpx.HTTPError, ValueError) as exc:
        raise QuestionAIError("AI service is not reachable") from exc


def generate_one(payload: dict, organization_id) -> dict:
    question = _post("generate-one", payload, organization_id).get("question")
    if not isinstance(question, dict) or not str(question.get("text") or "").strip():
        raise QuestionAIError("AI returned no question")
    return question


def critique(question: dict, organization_id) -> list[str]:
    """problems the second pass found, empty when it is happy."""
    result = _post("critic", {"question": question}, organization_id)
    if not isinstance(result.get("problems"), list):
        raise QuestionAIError("AI returned no review")
    return [str(p) for p in result["problems"] if str(p).strip()]
