"""Backend side of the AI service credentials."""
import httpx
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from jose import jwt

from app.api import deps
from app.core import ai_service
from app.core.config import settings
from app.main import app

KEY = "test-key-" + "x" * 32
COMPLETE = "/api/v1/live-interview-v2/session/00000000-0000-0000-0000-000000000001/complete"
CANDIDATE_ID = "00000000-0000-0000-0000-000000000002"


@pytest.fixture(autouse=True)
def service_key(monkeypatch):
    monkeypatch.setattr(settings, "AI_SERVICE_KEY", KEY)


@pytest.fixture
def client():
    async def no_db():
        yield None

    app.dependency_overrides[deps.get_db] = no_db
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_headers_carry_the_key():
    assert ai_service.ai_service_headers() == {"X-Service-Key": KEY}
    assert ai_service.ai_service_headers("org-1")["X-Organization-Id"] == "org-1"


@pytest.mark.parametrize("key", ["", "too-short"])
def test_missing_key_fails_loudly(monkeypatch, key):
    monkeypatch.setattr(settings, "AI_SERVICE_KEY", key)
    with pytest.raises(RuntimeError):
        ai_service.ai_service_headers()


def test_proctoring_token_is_scoped_and_short_lived():
    claims = jwt.decode(
        ai_service.create_proctoring_token(CANDIDATE_ID),
        KEY,
        algorithms=["HS256"],
        audience="eramatch-ai-service",
    )
    assert claims["sub"] == CANDIDATE_ID
    assert claims["scope"] == "proctoring"
    assert claims["exp"] - claims["iat"] == 900


@pytest.mark.parametrize("headers", [{}, {"X-Service-Key": ""}, {"X-Service-Key": "wrong"}])
def test_session_complete_needs_the_service_key(client, headers):
    assert client.post(COMPLETE, json={"transcript": []}, headers=headers).status_code == 401


def test_session_complete_accepts_the_service_key(client):
    resp = client.post(COMPLETE, json={}, headers={"X-Service-Key": KEY})
    assert resp.status_code == 422  # past auth, then the empty body is rejected


def test_proctoring_token_needs_a_candidate(client):
    assert client.post("/api/v1/candidate/proctoring-token").status_code in (401, 422)

    class Candidate:
        id = CANDIDATE_ID

    app.dependency_overrides[deps.get_current_candidate] = lambda: Candidate()
    body = client.post("/api/v1/candidate/proctoring-token").json()
    assert body["expires_in"] == 900 and body["token"].count(".") == 2


@pytest.mark.parametrize("path,upstream,extra", [
    ("query", "/llm/smart-rank", {"query": "python"}),
    ("job", "/llm/jd-rank", {"job_title": "Dev", "job_description": "Build"}),
])
def test_ranking_is_forwarded_with_the_key(client, monkeypatch, path, upstream, extra):
    url = f"/api/v1/candidates/rank/{path}"
    body = {"candidates": [{"id": "1", "name": "A"}], **extra}
    assert client.post(url, json=body).status_code in (401, 422)

    seen = {}

    async def fake_post(self, target, headers=None, json=None):
        seen.update(url=target, headers=headers, json=json)
        return httpx.Response(200, json={"ranked_ids": ["1"]}, request=httpx.Request("POST", target))

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)
    user = SimpleNamespace(organization_id="org-1")
    app.dependency_overrides[deps.require_recruiter] = lambda: user
    assert client.post(url, json=body).json() == {"ranked_ids": ["1"]}
    assert seen["url"].endswith(upstream)
    assert seen["headers"] == {"X-Service-Key": KEY, "X-Organization-Id": "org-1"}
    assert seen["json"]["candidates"][0]["id"] == "1"
