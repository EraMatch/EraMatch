"""timeouts, invalid replies, fallback, cache and the daily limit."""
import asyncio
import json
import os
import sys

import httpx
import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from config import settings  # noqa: E402
from services import llm_client  # noqa: E402

MESSAGES = [{"role": "user", "content": "hi"}]
SCHEMA = {"type": "object", "required": ["ok"], "properties": {"ok": {"type": "boolean"}}}


def nvidia(text):
    return httpx.Response(200, json={"choices": [{"message": {"content": text}}], "usage": {"total_tokens": 3}})


def ollama(text):
    return httpx.Response(200, json={"message": {"content": text}})


@pytest.fixture
def server(monkeypatch):
    """route(provider, request) -> response; records (provider, model)."""
    for name, value in {
        "NVIDIA_API_KEY": "test", "NVIDIA_BASE_URL": "http://nvidia.test/v1",
        "OLLAMA_HOST": "http://ollama.test", "LLM_RETRY_BASE_SECONDS": 0,
        "LLM_NVIDIA_RPM": 0, "LLM_DAILY_CALL_LIMIT": 0, "BACKEND_API_URL": "",
    }.items():
        monkeypatch.setattr(settings, name, value)
    llm_client.reset()
    state = {"calls": [], "route": None}

    def handler(request):
        provider = "nvidia" if request.url.host == "nvidia.test" else "ollama"
        state["calls"].append((provider, json.loads(request.content)["model"]))
        return state["route"](provider, request)

    monkeypatch.setattr(llm_client, "_transport", httpx.MockTransport(handler))
    yield state
    llm_client.reset()


def run(coro):
    return asyncio.run(coro)


def test_nvidia_answers_first_and_result_names_model_and_prompt(server):
    server["route"] = lambda p, r: nvidia('{"ok": true}')
    result = run(llm_client.complete("grading_a", MESSAGES, schema=SCHEMA))
    assert (result.provider, result.data) == ("nvidia", {"ok": True})
    assert result.model == settings.NVIDIA_GRADING_A_MODEL
    assert result.prompt_version


def test_timeout_is_retried_then_falls_back_to_ollama(server):
    def route(provider, request):
        if provider == "nvidia":
            raise httpx.ReadTimeout("slow", request=request)
        return ollama("fine")

    server["route"] = route
    result = run(llm_client.complete("ranking", MESSAGES))
    assert result.provider == "ollama"
    assert [p for p, _ in server["calls"]] == ["nvidia"] * 3 + ["ollama"]


def test_nothing_answers(server):
    server["route"] = lambda p, r: httpx.Response(503)
    with pytest.raises(llm_client.LLMUnavailable):
        run(llm_client.complete("ranking", MESSAGES))


@pytest.mark.parametrize("reply", ["not json", '{"ok": "yes"}', '{}', ""])
def test_invalid_reply_is_never_returned_or_cached(server, reply):
    server["route"] = lambda p, r: (nvidia if p == "nvidia" else ollama)(reply)
    for _ in range(2):
        with pytest.raises(llm_client.LLMInvalidOutput):
            run(llm_client.complete("grading_a", MESSAGES, schema=SCHEMA))
    assert len(server["calls"]) == 8  # two per provider, both times


def test_same_question_is_cached_only_at_temperature_zero(server):
    server["route"] = lambda p, r: nvidia("same")
    for task in ("ranking", "ranking", "question_generation", "question_generation"):
        run(llm_client.complete(task, MESSAGES))
    assert len(server["calls"]) == 3


def test_daily_limit(server, monkeypatch):
    monkeypatch.setattr(settings, "LLM_DAILY_CALL_LIMIT", 1)
    server["route"] = lambda p, r: nvidia("x")
    run(llm_client.complete("interviewer", MESSAGES, organization_id="org"))
    with pytest.raises(llm_client.LLMUnavailable, match="daily"):
        run(llm_client.complete("interviewer", MESSAGES, organization_id="org"))
    run(llm_client.complete("interviewer", MESSAGES, organization_id="other"))


def test_organization_settings_choose_the_model(server, monkeypatch):
    monkeypatch.setattr(settings, "BACKEND_API_URL", "http://backend.test")
    llm_client._settings_cache["org"] = (
        llm_client.time.monotonic(),
        {"models": {"ranking": {"provider": "ollama", "model": "picked"}}},
    )
    server["route"] = lambda p, r: ollama("x")
    run(llm_client.complete("ranking", MESSAGES, organization_id="org"))
    assert server["calls"] == [("ollama", "picked")]
