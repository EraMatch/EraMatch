"""The model check calls only the configured provider and fails closed."""
import asyncio

import httpx
import pytest

from config import settings
from routers import model_test

ASYNC_CLIENT = httpx.AsyncClient


def run(monkeypatch, handler, provider="nvidia", model="m"):
    monkeypatch.setattr(
        model_test.httpx, "AsyncClient",
        lambda **kw: ASYNC_CLIENT(transport=httpx.MockTransport(handler), **kw),
    )
    return asyncio.run(model_test.test_model(model_test.ModelTest(provider=provider, model=model)))


@pytest.mark.parametrize(
    "provider,reply",
    [
        ("nvidia", {"choices": [{"message": {"content": "ok"}}]}),
        ("ollama", {"message": {"content": "ok"}}),
    ],
)
def test_a_model_that_answers_passes(monkeypatch, provider, reply):
    monkeypatch.setattr(settings, "NVIDIA_BASE_URL", "http://fake.test/v1")
    monkeypatch.setattr(settings, "OLLAMA_HOST", "http://fake.test")
    seen = []

    def handler(request):
        seen.append(request.url.host)
        return httpx.Response(200, json=reply)

    assert run(monkeypatch, handler, provider)["ok"] is True
    assert seen == ["fake.test"]


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(404),
        httpx.Response(200, json={}),
        httpx.Response(200, text="not json"),
        httpx.Response(200, json={"choices": [{"message": {"content": " "}}]}),
    ],
)
def test_anything_else_fails(monkeypatch, response):
    assert run(monkeypatch, lambda request: response)["ok"] is False


def test_addresses_are_not_accepted_as_model_names():
    with pytest.raises(ValueError):
        model_test.ModelTest(provider="nvidia", model="http://evil.example")


def served(monkeypatch, handler):
    monkeypatch.setattr(settings, "NVIDIA_BASE_URL", "http://fake.test/v1")
    monkeypatch.setattr(
        model_test.httpx, "AsyncClient",
        lambda **kw: ASYNC_CLIENT(transport=httpx.MockTransport(handler), **kw),
    )
    return asyncio.run(model_test.served_models())["nvidia"]


def test_the_served_list_is_cached_without_a_key(monkeypatch):
    model_test._served.clear()
    seen = []

    def handler(request):
        seen.append((str(request.url), "authorization" in request.headers))
        return httpx.Response(200, json={"data": [{"id": "z"}, {"id": "a"}]})

    assert served(monkeypatch, handler) == ["a", "z"]
    assert served(monkeypatch, handler) == ["a", "z"]
    assert seen == [("http://fake.test/v1/models", False)]


@pytest.mark.parametrize("response", [httpx.Response(500), httpx.Response(200, json={}), httpx.Response(200, json={"data": []})])
def test_an_unreadable_list_is_unknown_and_not_cached(monkeypatch, response):
    model_test._served.clear()
    assert served(monkeypatch, lambda request: response) is None
    assert model_test._served == {}


def test_defaults_follow_the_env_and_the_graders_differ(monkeypatch):
    monkeypatch.setattr(settings, "NVIDIA_API_KEY", "k")
    monkeypatch.setattr(settings, "NVIDIA_MODEL", "main")
    monkeypatch.setattr(settings, "NVIDIA_GRADING_A_MODEL", "a")
    monkeypatch.setattr(settings, "NVIDIA_GRADING_B_MODEL", "b")
    shown = asyncio.run(model_test.defaults())
    assert (shown["ranking"], shown["grading_a"], shown["grading_b"]) == ("nvidia main", "nvidia a", "nvidia b")
    # both graders on one model is refused when grading, so no default is shown
    monkeypatch.setattr(settings, "NVIDIA_GRADING_B_MODEL", "a")
    assert "grading_b" not in asyncio.run(model_test.defaults())
