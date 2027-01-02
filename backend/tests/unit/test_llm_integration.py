"""the backend reaches models only through the ai service."""
import json
from pathlib import Path

import httpx
import pytest

from app.core.config import settings
from app.integrations import llm

REPLY = {"text": "hello", "data": None, "provider": "nvidia", "model": "m", "prompt_version": "p", "usage": {}}


def _serve(monkeypatch, status, body=REPLY):
    seen = []

    def handler(request):
        seen.append((request.url.path, json.loads(request.content), request.headers))
        return httpx.Response(status, json=body)

    monkeypatch.setattr(settings, "AI_SERVICE_KEY", "k" * 32)
    real = httpx.AsyncClient
    monkeypatch.setattr(llm.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler)))
    return seen


@pytest.mark.asyncio
async def test_chat_model_posts_to_the_ai_service(monkeypatch):
    seen = _serve(monkeypatch, 200)
    answer = await llm.get_llm("gemini", task="ranking", organization_id="org").ainvoke("hi")
    path, body, headers = seen[0]
    assert answer.content == "hello"
    assert path == "/llm/complete"
    assert body["task"] == "ranking"
    assert body["messages"] == [{"role": "user", "content": "hi"}]
    assert headers["X-Organization-Id"] == "org"


@pytest.mark.asyncio
@pytest.mark.parametrize("status,error", [(503, llm.AIUnavailable), (502, llm.AIInvalidOutput)])
async def test_failures_raise(monkeypatch, status, error):
    _serve(monkeypatch, status, {"detail": "no"})
    with pytest.raises(error):
        await llm.complete("grading_a", [{"role": "user", "content": "x"}])


def test_no_provider_sdk_in_the_integration():
    source = Path(llm.__file__).read_text()
    for sdk in ("langchain_ollama", "langchain_google", "langchain_groq", "langchain_openai"):
        assert sdk not in source
