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


def backend(monkeypatch, saved):
    """a backend that serves saved["value"], and both providers."""
    monkeypatch.setattr(settings, "BACKEND_API_URL", "http://backend.test")
    used = []

    def handler(request):
        if request.url.host == "backend.test":
            assert request.url.params["organization_id"] == "org"
            assert request.headers["X-Service-Key"] == settings.AI_SERVICE_KEY
            if saved["value"] is None:
                raise httpx.ConnectError("down", request=request)
            return httpx.Response(200, json=saved["value"])
        model = json.loads(request.content)["model"]
        used.append(model)
        if model.startswith("broken"):
            return httpx.Response(404)
        return (nvidia if request.url.host == "nvidia.test" else ollama)("x")

    monkeypatch.setattr(llm_client, "_transport", httpx.MockTransport(handler))
    return used


def choice(model, fallback=None):
    value = {"provider": "nvidia", "model": model}
    if fallback:
        value["fallback"] = {"provider": "ollama", "model": fallback}
    return value


def test_a_changed_setting_is_used_after_the_cache_time(server, monkeypatch):
    saved = {"value": {"models": {"ranking": choice("first")}}}
    used = backend(monkeypatch, saved)
    clock = [1000.0]
    monkeypatch.setattr(llm_client.time, "monotonic", lambda: clock[0])

    def ask():
        run(llm_client.complete("ranking", MESSAGES, organization_id="org", temperature=1))

    ask()
    saved["value"] = {"models": {"ranking": choice("second")}}
    ask()
    clock[0] += llm_client.SETTINGS_TTL + 1
    ask()
    assert used == ["first", "first", "second"]


def test_env_models_when_settings_are_down(server, monkeypatch):
    used = backend(monkeypatch, {"value": None})
    run(llm_client.complete("ranking", MESSAGES, organization_id="org"))
    assert used == [settings.NVIDIA_MODEL]


def test_the_saved_fallback_is_used(server, monkeypatch):
    used = backend(monkeypatch, {"value": {"models": {"ranking": choice("broken", "spare")}}})
    run(llm_client.complete("ranking", MESSAGES, organization_id="org"))
    assert used == ["broken", "spare"]


def test_second_grader_is_refused_when_it_would_be_the_same_model(server, monkeypatch):
    # b set by the organization to what a gets from env
    saved = {"value": {"models": {"grading_b": choice(settings.NVIDIA_GRADING_A_MODEL)}}}
    used = backend(monkeypatch, saved)
    with pytest.raises(llm_client.SameGrader):
        run(llm_client.complete("grading_b", MESSAGES, organization_id="org"))
    assert used == []


def test_second_grader_never_falls_back_to_the_first_model(server, monkeypatch):
    saved = {"value": {"models": {"grading_a": choice("one"), "grading_b": choice("broken", "x")}}}
    saved["value"]["models"]["grading_b"]["fallback"] = {"provider": "nvidia", "model": "one"}
    used = backend(monkeypatch, saved)
    with pytest.raises(llm_client.LLMUnavailable):
        run(llm_client.complete("grading_b", MESSAGES, organization_id="org"))
    assert used == ["broken"]
