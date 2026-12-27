"""Technical admin settings: permission, password re-entry, model test, history and rollback."""
from datetime import timedelta

import pytest

import app.models as m
from app.core.config import settings
from app.core.security import create_access_token
from app.services import ai_settings
from world import PASSWORD

BASE = "/api/v1/technical-settings"
NEW = {
    "models": {"grading_a": {"provider": "nvidia", "model": "qwen/qwen4-35b-a3b", "temperature": 0}},
    "limits": {"daily_calls": 500},
}
ROUTES = [
    ("get", "", None),
    ("get", "/history", None),
    ("post", "/unlock", {"password": PASSWORD}),
    ("post", "/test", {"provider": "nvidia", "model": "m"}),
    ("post", "/preview", NEW),
    ("post", "/apply", {"settings": NEW, "version": None}),
    ("post", "/rollback/00000000-0000-0000-0000-000000000001", None),
]


class Tested(list):
    served: list | None = ["qwen/qwen4-35b-a3b", "z-ai/glm-5.3-flash", "fine", "m"]


@pytest.fixture
def ai(monkeypatch):
    """Stands in for the ai-service. Model names containing "broken" fail."""
    tested = Tested()

    async def call(method, path, **kwargs):
        if path == "/model-test/served":
            return {"nvidia": tested.served}
        if path == "/model-test/defaults":
            return {"grading_a": "nvidia m1", "unknown": "x"}
        if path == "/model-test/keys":
            return {"nvidia": True, "ollama": False}
        tested.append(kwargs["json"]["model"])
        return {"ok": "broken" not in kwargs["json"]["model"], "message": "tested"}

    monkeypatch.setattr(ai_settings, "_ai_service", call)
    return tested


@pytest.fixture
def world(client, two_orgs, ai):
    mine, other = two_orgs
    for w in two_orgs:
        reply = client.put(
            f"{BASE}/grants/{w.users['technical'].id}", json={"granted": True}, headers=w.headers["admin"]
        )
        assert reply.status_code == 200, reply.text
        w.tech = w.headers["technical"]
        token = client.post(f"{BASE}/unlock", json={"password": PASSWORD}, headers=w.tech).json()["token"]
        w.elevated = {**w.tech, "X-Elevated-Token": token}
    return mine, other


def apply(client, world, values, version=None):
    return client.post(f"{BASE}/apply", json={"settings": values, "version": version}, headers=world.elevated)


@pytest.mark.parametrize("role", ["admin", "hr", "technical", "candidate"])
def test_roles_without_the_permission_are_refused(client, two_orgs, ai, role):
    mine, _ = two_orgs
    for method, path, body in ROUTES:
        reply = client.request(method, BASE + path, json=body, headers=mine.headers[role])
        assert reply.status_code == (401 if role == "candidate" else 403), (path, reply.text)
    for method, path, body in ROUTES:
        assert client.request(method, BASE + path, json=body).status_code == 422, path


def test_only_the_org_admin_grants_and_only_inside_the_organization(client, two_orgs, ai):
    mine, other = two_orgs
    url = f"{BASE}/grants/{mine.users['technical'].id}"
    for role in ("hr", "technical", "candidate"):
        reply = client.put(url, json={"granted": True}, headers=mine.headers[role])
        assert reply.status_code == 401
        assert client.get(f"{BASE}/grants", headers=mine.headers[role]).status_code == 401
    assert client.put(url, json={"granted": True}, headers=other.headers["admin"]).status_code == 404
    listed = client.get(f"{BASE}/grants", headers=other.headers["admin"])
    assert mine.tag not in listed.text and other.tag in listed.text
    access = client.get(f"{BASE}/access", headers=mine.headers["technical"]).json()
    assert access == {"allowed": False}


def test_changes_need_the_password_again(client, world):
    mine, other = world
    body = {"settings": NEW, "version": None}
    expired = create_access_token(mine.users["technical"].id, timedelta(seconds=-1), {"type": "elevated"})
    session_token = mine.tech["Authorization"].split()[1]
    for token in (None, expired, session_token, other.elevated["X-Elevated-Token"]):
        headers = {**mine.tech, **({"X-Elevated-Token": token} if token else {})}
        assert client.post(f"{BASE}/apply", json=body, headers=headers).status_code == 403
    wrong = client.post(f"{BASE}/unlock", json={"password": "wrong"}, headers=mine.tech)
    assert wrong.status_code == 403
    # the short-lived token is not a login
    elevated = {"Authorization": f"Bearer {mine.elevated['X-Elevated-Token']}"}
    assert client.get(BASE, headers=elevated).status_code == 401


def test_password_guessing_is_limited(client, world):
    mine, _ = world
    codes = [
        client.post(f"{BASE}/unlock", json={"password": "wrong"}, headers=mine.tech).status_code
        for _ in range(6)
    ]
    assert codes == [403] * 5 + [429]


def test_a_model_that_fails_its_test_is_not_applied(client, world):
    mine, _ = world
    broken = {"models": {"ranking": {
        "provider": "nvidia", "model": "fine", "fallback": {"provider": "ollama", "model": "broken"},
    }}}
    reply = apply(client, mine, broken)
    assert reply.status_code == 422 and "failed its test" in reply.json()["detail"]
    assert client.get(BASE, headers=mine.tech).json()["settings"]["models"] == {}
    assert client.get(f"{BASE}/history", headers=mine.tech).json() == []


@pytest.mark.parametrize(
    "bad",
    [
        {"models": {"grading_a": {"provider": "evil", "model": "m"}}},
        {"models": {"grading_a": {"provider": "nvidia", "model": "http://evil.example"}}},
        {"models": {"grading_a": {"provider": "nvidia", "model": "m", "base_url": "http://x"}}},
        {"models": {"grading_a": {"provider": "nvidia", "model": "m", "api_key": "k"}}},
        {"models": {"grading_a": {"provider": "nvidia", "model": "m", "temperature": 9}}},
        {"models": {"nonsense": {"provider": "nvidia", "model": "m"}}},
        {"limits": {"daily_calls": -1}},
        {"ocr": {"engine": "other"}},
        {"speech": {"stt": "other"}},
        {"api_keys": {"nvidia": "k"}},
    ],
)
def test_values_outside_the_allowlist_are_rejected(client, world, bad):
    mine, _ = world
    assert apply(client, mine, bad).status_code == 422


def test_apply_history_rollback_and_isolation(client, world, ai):
    mine, other = world
    preview = client.post(f"{BASE}/preview", json=NEW, headers=mine.elevated).json()["changes"]
    assert {"path": "limits.daily_calls", "before": None, "after": 500} in preview

    first = apply(client, mine, NEW)
    assert first.status_code == 200, first.text
    version = first.json()["version"]
    assert apply(client, mine, {**NEW, "limits": {"daily_calls": 1}}).status_code == 409
    second = apply(client, mine, {**NEW, "limits": {"daily_calls": 1}}, version)
    assert second.status_code == 200, second.text
    assert ai == ["qwen/qwen4-35b-a3b"]  # unchanged models are not tested again

    read = client.get(BASE, headers=mine.tech).json()
    assert read["settings"]["limits"] == {"daily_calls": 1}
    assert read["keys"] == {"nvidia": True, "ollama": False}
    assert read["defaults"] == {"grading_a": "nvidia m1"}

    # the other organization sees and can undo nothing
    theirs = client.get(BASE, headers=other.tech).json()
    assert theirs["settings"]["models"] == {} and theirs["version"] is None
    assert client.get(f"{BASE}/history", headers=other.tech).json() == []
    change = second.json()["version"]
    assert client.post(f"{BASE}/rollback/{change}", headers=other.elevated).status_code == 404

    assert client.post(f"{BASE}/rollback/{change}", headers=mine.elevated).status_code == 200
    assert client.get(BASE, headers=mine.tech).json()["settings"]["limits"] == {"daily_calls": 500}
    log = client.get(f"{BASE}/history", headers=mine.tech).json()
    assert [entry["action"] for entry in log] == ["rollback", "apply", "apply"]


def test_internal_endpoint_needs_the_service_key(client, world, monkeypatch):
    mine, other = world
    key = "k" * 40
    monkeypatch.setattr(settings, "AI_SERVICE_KEY", key)
    assert apply(client, mine, NEW).status_code == 200
    url = f"/api/v1/internal/ai-settings?organization_id={mine.org.id}"
    for headers in ({}, mine.headers["admin"], mine.tech, {"X-Service-Key": "nope"}):
        assert client.get(url, headers=headers).status_code == 401
    reply = client.get(url, headers={"X-Service-Key": key}).json()
    assert set(reply) == {"models", "limits", "ocr", "speech"}
    assert reply["models"]["grading_a"]["provider"] == "nvidia"
    theirs = client.get(
        f"/api/v1/internal/ai-settings?organization_id={other.org.id}", headers={"X-Service-Key": key}
    ).json()
    assert theirs == {"models": {}, "limits": {}, "ocr": {}, "speech": {}}


def grader(model, provider="nvidia"):
    return {"provider": provider, "model": model}


def test_an_nvidia_model_must_be_served(client, world, ai):
    mine, _ = world
    reply = apply(client, mine, {"models": {"ranking": grader("vendor/retired")}})
    assert reply.status_code == 422 and "does not serve vendor/retired" in reply.json()["detail"]
    fallback = {"models": {"ranking": {**grader("fine"), "fallback": grader("vendor/retired")}}}
    assert apply(client, mine, fallback).status_code == 422
    assert ai == []
    # other providers are not on that list
    assert apply(client, mine, {"models": {"ranking": grader("gemma3", "ollama")}}).status_code == 200


def test_a_saved_model_that_was_retired_is_flagged(client, world, ai):
    mine, _ = world
    saved = apply(client, mine, {"models": {"ranking": grader("fine")}})
    assert saved.json()["warnings"] == []
    assert client.get(BASE, headers=mine.tech).json()["not_served"] == []
    ai.served = ["z-ai/glm-5.3-flash"]
    assert client.get(BASE, headers=mine.tech).json()["not_served"] == ["ranking"]
    # it does not block other changes
    values = {"models": {"ranking": grader("fine")}, "limits": {"daily_calls": 5}}
    assert apply(client, mine, values, saved.json()["version"]).status_code == 200


def test_an_unreadable_list_allows_with_a_warning(client, world, ai):
    mine, _ = world
    ai.served = None
    reply = apply(client, mine, {"models": {"ranking": grader("vendor/unknown")}})
    assert reply.status_code == 200
    assert "not checked" in reply.json()["warnings"][0]


def test_the_two_graders_must_differ(client, world):
    mine, _ = world
    same = {"models": {"grading_a": grader("fine"), "grading_b": grader("fine")}}
    reply = apply(client, mine, same)
    assert reply.status_code == 422 and "different models" in reply.text
