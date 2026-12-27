"""Access rules of the real AI service app: who can call which endpoint."""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import jwt
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import service_auth
from config import settings
from main import app
from routers import proctoring

KEY = "test-key-" + "x" * 32
SERVICE = {"X-Service-Key": KEY}
PUBLIC = {"/health", "/docs", "/docs/oauth2-redirect", "/redoc", "/openapi.json"}
CANDIDATE_ENDPOINTS = {
    "/proctoring/face",
    "/proctoring/voice",
    "/proctoring/gaze",
    "/proctoring/emotion",
    "/proctoring/environment",
    "/proctoring/analyze-frame",
    "/proctoring/browser-event",
    "/proctoring/extract-face-encoding",
}


@pytest.fixture(autouse=True)
def service_key(monkeypatch):
    monkeypatch.setattr(settings, "AI_SERVICE_KEY", KEY)


class FakeRedis:
    """In-memory stand-in, so these tests need no Redis server."""

    def __init__(self):
        self.store = {}

    def get(self, key):
        return self.store.get(key)

    def set(self, key, value, ex=None):
        self.store[key] = value

    def keys(self, pattern):
        return list(self.store)


@pytest.fixture(autouse=True)
def fake_redis(monkeypatch):
    monkeypatch.setattr(proctoring.SESSION_MANAGER, "redis_client", FakeRedis())


@pytest.fixture
def client():
    # Not used as a context manager, so startup does not download Whisper.
    return TestClient(app)


def make_token(key=KEY, minutes=5, **overrides):
    claims = {
        "sub": "candidate-1",
        "aud": "eramatch-ai-service",
        "scope": "proctoring",
        "exp": datetime.now(timezone.utc) + timedelta(minutes=minutes),
        **overrides,
    }
    return jwt.encode(
        {k: v for k, v in claims.items() if v is not None}, key, algorithm="HS256"
    )


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def http_endpoints():
    for path, operations in app.openapi()["paths"].items():
        if path in PUBLIC:
            continue
        for method in operations:
            yield method.upper(), path


ENDPOINTS = sorted(http_endpoints())


def call(client, method, path, headers=None):
    return client.request(method, path.replace("{session_id}", "s1"), headers=headers)


def test_health_is_public(client):
    assert client.get("/health").status_code == 200


def test_endpoints_were_discovered():
    assert len(ENDPOINTS) > 30
    assert CANDIDATE_ENDPOINTS <= {path for _, path in ENDPOINTS}


@pytest.mark.parametrize("method,path", ENDPOINTS)
def test_anonymous_is_rejected_everywhere(client, method, path):
    assert call(client, method, path).status_code == 401


@pytest.mark.parametrize("method,path", ENDPOINTS)
def test_candidate_token_only_opens_proctoring(client, method, path):
    status = call(client, method, path, bearer(make_token())).status_code
    if path in CANDIDATE_ENDPOINTS:
        assert status == 422  # authenticated, then the empty body is rejected
    else:
        assert status == 401


def test_service_key_opens_service_and_proctoring_endpoints(client):
    assert client.post("/llm/chat", headers=SERVICE).status_code == 422
    assert client.post("/proctoring/face", headers=SERVICE).status_code == 422
    assert client.get("/proctoring/sessions", headers=SERVICE).status_code == 200


@pytest.mark.parametrize("key", ["", "wrong", KEY[:-1], KEY + "x"])
def test_wrong_service_key_is_rejected(client, key):
    assert client.post("/llm/chat", headers={"X-Service-Key": key}).status_code == 401


@pytest.mark.parametrize(
    "token",
    [
        "not-a-jwt",
        make_token(key="another-key-" + "y" * 32),
        make_token(minutes=-1),
        make_token(aud="something-else"),
        make_token(aud=None),
        make_token(exp=None),
        make_token(sub=None),
        make_token(scope="admin"),
        make_token(scope=None),
        jwt.encode({"sub": "c", "aud": "eramatch-ai-service", "scope": "proctoring"}, None, algorithm="none"),
    ],
)
def test_bad_tokens_are_rejected(client, token):
    assert client.post("/proctoring/face", headers=bearer(token)).status_code == 401


@pytest.mark.parametrize("key", ["", "too-short"])
def test_unusable_key_fails_closed(monkeypatch, key):
    monkeypatch.setattr(settings, "AI_SERVICE_KEY", key)
    with pytest.raises(RuntimeError):
        service_auth.ensure_configured()
    client = TestClient(app, raise_server_exceptions=False)
    assert client.post("/llm/chat", headers={"X-Service-Key": key}).status_code == 500


def test_audio_stream_accepts_a_candidate_token(client):
    with client.websocket_connect(
        "/proctoring/ws/audio-stream/s1", subprotocols=["bearer", make_token()]
    ) as ws:
        assert ws.accepted_subprotocol == "bearer"


@pytest.mark.parametrize("protocols", [None, ["bearer"], ["bearer", "bad"], ["other", make_token()]])
def test_audio_stream_rejects_everyone_else(client, protocols):
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(
            "/proctoring/ws/audio-stream/s1", subprotocols=protocols
        ):
            pass


def test_cors_only_allows_known_origins(client):
    ok = client.get("/health", headers={"Origin": "http://localhost:5174"})
    assert ok.headers["access-control-allow-origin"] == "http://localhost:5174"
    other = client.get("/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in other.headers


def test_webhook_secret_has_no_default():
    assert type(settings).model_fields["WEBHOOK_SECRET"].is_required()
