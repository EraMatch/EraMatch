"""
model calls from the backend. every one goes through the ai service
(POST /llm/complete), which picks the provider, retries and limits.

    result = await complete("grading_a", messages, schema=SCHEMA)
    llm = get_llm(task="question_generation")   # langchain chat model
"""
from typing import Any, Literal

import httpx
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from app.core.ai_service import ai_service_headers
from app.core.config import settings

# kept for callers that still name a provider; the ai service decides
LLMProvider = Literal["ollama", "gemini", "groq", "openai"]

TIMEOUT_SECONDS = 180


class AIUnavailable(Exception):
    """the ai service or every model behind it did not answer."""


class AISameGrader(Exception):
    """both graders resolve to one model, so there is no second opinion."""


class AIInvalidOutput(Exception):
    """a model answered but not in the asked shape."""


def _request(task, messages, schema, organization_id, temperature, prompt_version) -> dict:
    headers = ai_service_headers(organization_id)
    body = {
        "task": task,
        "messages": messages,
        "schema": schema,
        "organization_id": str(organization_id) if organization_id else None,
        "temperature": temperature,
        "prompt_version": prompt_version,
    }
    url = f"{settings.AI_SERVICE_URL.rstrip('/')}/llm/complete"
    return {"url": url, "json": body, "headers": headers}


def _read(response: httpx.Response) -> dict:
    if response.status_code == 409:
        raise AISameGrader(response.text[:200])
    if response.status_code == 502:
        raise AIInvalidOutput(response.text[:200])
    if response.status_code != 200:
        raise AIUnavailable(f"ai service status code: {response.status_code}")
    return response.json()


async def complete(
    task: str,
    messages: list[dict],
    schema: dict | None = None,
    organization_id=None,
    temperature: float | None = None,
    prompt_version: str | None = None,
) -> dict:
    """returns {text, data, provider, model, prompt_version, usage}."""
    request = _request(task, messages, schema, organization_id, temperature, prompt_version)
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS) as client:
            response = await client.post(**request)
    except httpx.HTTPError as exc:
        raise AIUnavailable(type(exc).__name__) from exc
    return _read(response)


_ROLES = {"human": "user", "ai": "assistant"}


def _to_dicts(messages: list[BaseMessage]) -> list[dict]:
    return [{"role": _ROLES.get(m.type, m.type), "content": m.content} for m in messages]


class AIServiceChat(BaseChatModel):
    task: str = "interviewer"
    temperature: float | None = None
    organization_id: str | None = None

    @property
    def _llm_type(self) -> str:
        return "ai-service"

    def _result(self, data: dict) -> ChatResult:
        message = AIMessage(content=data["text"], response_metadata={"model_name": data["model"]})
        return ChatResult(generations=[ChatGeneration(message=message)])

    def _generate(self, messages, stop=None, run_manager=None, **kwargs: Any) -> ChatResult:
        request = _request(self.task, _to_dicts(messages), None, self.organization_id, self.temperature, None)
        try:
            with httpx.Client(timeout=TIMEOUT_SECONDS) as client:
                response = client.post(**request)
        except httpx.HTTPError as exc:
            raise AIUnavailable(type(exc).__name__) from exc
        return self._result(_read(response))

    async def _agenerate(self, messages, stop=None, run_manager=None, **kwargs: Any) -> ChatResult:
        return self._result(
            await complete(
                self.task,
                _to_dicts(messages),
                organization_id=self.organization_id,
                temperature=self.temperature,
            )
        )


def get_llm(
    provider: LLMProvider = "gemini",
    model: str | None = None,
    temperature: float = 0.7,
    task: str = "interviewer",
    organization_id: str | None = None,
) -> BaseChatModel:
    """a langchain chat model. provider and model are ignored, see the ai settings."""
    return AIServiceChat(task=task, temperature=temperature, organization_id=organization_id)
