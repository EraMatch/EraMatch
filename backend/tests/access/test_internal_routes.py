"""Monitoring, debug, task log and import preflight routes."""
import json
import uuid

import pytest

from app.api.v1 import background_tasks, debug
from app.core.config import settings
from world import add_interview

BASE = "/api/v1"
CSV = {"file": ("q.csv", b"question,type\nwhat,essay\n", "text/csv")}
PDF = {"file": ("q.txt", b"hello", "text/plain")}


def routes(world, response_id):
    return [
        ("get", "/interview/monitoring/candidates", {}),
        ("get", f"/interview/monitoring/responses/{world.candidate.id}", {}),
        ("get", "/interview/monitoring/assessment-candidates", {}),
        ("get", f"/interview/monitoring/assessment-responses/{world.candidate.id}", {}),
        ("get", f"/background-tasks/{response_id}/logs", {}),
        ("post", "/questions/import/preflight", {"files": PDF}),
        ("post", "/questions/import/spreadsheet/preflight", {"files": CSV}),
    ]


def test_anonymous_and_candidates_are_refused(client, db, two_orgs):
    mine, _ = two_orgs
    _, response = add_interview(db, mine)
    for method, path, extra in routes(mine, response.response_id):
        for headers in ({}, mine.headers["candidate"]):
            reply = client.request(method, BASE + path, headers=headers, **extra)
            assert reply.status_code in (401, 403, 422), (path, reply.status_code)
            assert mine.tag not in reply.text


@pytest.mark.parametrize("role", ["admin", "hr", "technical"])
def test_recruiters_are_allowed(client, db, two_orgs, role):
    mine, _ = two_orgs
    _, response = add_interview(db, mine)
    for method, path, extra in routes(mine, response.response_id):
        reply = client.request(method, BASE + path, headers=mine.headers[role], **extra)
        assert reply.status_code == 200, (path, reply.text)


def test_monitoring_shows_only_the_callers_organization(client, db, two_orgs):
    mine, other = two_orgs
    add_interview(db, mine)
    add_interview(db, other)
    listed = client.get(f"{BASE}/interview/monitoring/candidates", headers=mine.headers["hr"])
    assert mine.tag in listed.text and other.tag not in listed.text
    theirs = client.get(
        f"{BASE}/interview/monitoring/responses/{other.candidate.id}", headers=mine.headers["hr"]
    )
    assert theirs.json() == []


def test_task_logs_and_delete_are_scoped(client, db, two_orgs):
    mine, other = two_orgs
    _, response = add_interview(db, other)
    url = f"{BASE}/background-tasks/{response.response_id}"
    assert client.get(f"{url}/logs", headers=mine.headers["admin"]).status_code == 404
    deleted = client.delete(f"{url}?task_category=video", headers=mine.headers["admin"])
    assert deleted.status_code == 404
    assert client.get(f"{url}/logs", headers=other.headers["admin"]).status_code == 200


@pytest.fixture
def debug_log(tmp_path, monkeypatch, db, two_orgs):
    mine, other = two_orgs
    ids = [str(add_interview(db, w)[1].response_id) for w in two_orgs]
    path = tmp_path / "log.json"
    path.write_text(json.dumps([{"data": {"response_id": i}} for i in ids]))
    monkeypatch.setattr(debug, "DEBUG_LOG_PATH", path)
    return mine, ids, path


def test_debug_routes_are_off_by_default(client, debug_log):
    mine, ids, _ = debug_log
    assert settings.model_fields["DEBUG"].default is False
    for path in ("/debug/video-processing", f"/debug/video-processing/{ids[0]}"):
        assert client.get(BASE + path, headers=mine.headers["admin"]).status_code == 404


def test_debug_routes_need_an_admin_and_stay_in_the_organization(client, debug_log, monkeypatch):
    mine, ids, path = debug_log
    monkeypatch.setattr(settings, "DEBUG", True)
    url = f"{BASE}/debug/video-processing"
    for headers in ({}, mine.headers["hr"], mine.headers["technical"], mine.headers["candidate"]):
        assert client.get(url, headers=headers).status_code in (401, 403, 422)
        assert client.delete(url, headers=headers).status_code in (401, 403, 422)

    logs = client.get(url, headers=mine.headers["admin"]).json()["logs"]
    assert [log["data"]["response_id"] for log in logs] == ids[:1]
    assert client.get(f"{url}/{ids[1]}", headers=mine.headers["admin"]).status_code == 404

    assert client.delete(url, headers=mine.headers["admin"]).status_code == 200
    assert [log["data"]["response_id"] for log in json.loads(path.read_text())] == ids[1:]
