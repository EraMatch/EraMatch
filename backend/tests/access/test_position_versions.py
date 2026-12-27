"""Editing an approved position keeps the approved version until the edit passes review."""
import pytest

import app.models as m
from worker.tasks.qag import generate_position_qag

BASE = "/api/v1"


@pytest.fixture
def world(db, two_orgs, monkeypatch):
    monkeypatch.setattr(generate_position_qag, "delay", lambda **_: None)
    mine, other = two_orgs
    mine.position.assigned_tech_id = mine.users["technical"].id
    db.add(mine.position)
    db.commit()
    return mine, other


def url(world):
    return f"{BASE}/recruiter/positions/{world.position.id}"


def live(db, world):
    db.expire_all()
    return db.get(m.Position, world.position.id)


def edit(client, world, **fields):
    reply = client.patch(url(world), json=fields, headers=world.headers["hr"])
    assert reply.status_code == 200, reply.text
    return reply.json()


def requests(db, world):
    from sqlmodel import select

    db.expire_all()
    return db.exec(select(m.ApprovalRequest).where(m.ApprovalRequest.entity_id == world.position.id)).all()


def admin_decides(client, world, request, verdict):
    reply = client.patch(
        f"{BASE}/admin/requests/{request.id}/{verdict}",
        json={"status": verdict}, headers=world.headers["admin"],
    )
    assert reply.status_code == 200, reply.text


def tech_reviews(client, world, request, status):
    reply = client.patch(
        f"{BASE}/recruiter/requests/{request.id}/review",
        json={"status": status}, headers=world.headers["technical"],
    )
    assert reply.status_code == 200, reply.text


def test_an_edit_does_not_change_the_live_position(client, db, world):
    mine, _ = world
    reply = edit(client, mine, job_title="Staff Engineer", benefits=["gym"])
    assert reply["jobTitle"] == "Backend Engineer"
    edit(client, mine, job_description="new description")
    (request,) = requests(db, mine)
    assert request.data["changes"] == {
        "job_title": "Staff Engineer", "benefits": ["gym"], "job_description": "new description",
    }
    position = live(db, mine)
    assert (position.job_title, position.job_description, position.status) == (
        "Backend Engineer", "original description", "open",
    )


def test_saving_current_values_asks_for_no_review(client, db, world):
    mine, _ = world
    edit(client, mine, job_title="Backend Engineer", location_data={"office_location": ""})
    assert requests(db, mine) == []


@pytest.mark.parametrize("stage", ["admin", "technical"])
def test_rejecting_an_edit_keeps_the_approved_version(client, db, world, stage):
    mine, _ = world
    edit(client, mine, job_title="Staff Engineer")
    (request,) = requests(db, mine)
    if stage == "admin":
        admin_decides(client, mine, request, "reject")
    else:
        admin_decides(client, mine, request, "approve")
        tech_reviews(client, mine, request, "rejected")
    position = live(db, mine)
    assert (position.job_title, position.status, position.is_deleted) == ("Backend Engineer", "open", False)
    assert requests(db, mine)[0].status == "rejected"


def test_an_approved_edit_goes_live(client, db, world):
    mine, _ = world
    edit(client, mine, job_title="Staff Engineer", salary_min=10.5)
    (request,) = requests(db, mine)
    admin_decides(client, mine, request, "approve")
    assert live(db, mine).job_title == "Backend Engineer"
    listed = client.get(f"{BASE}/recruiter/requests/assigned", headers=mine.headers["technical"]).json()
    assert listed[0]["position_data"]["job_title"] == "Staff Engineer"
    tech_reviews(client, mine, request, "approved")
    position = live(db, mine)
    assert (position.job_title, float(position.salary_min), position.status) == ("Staff Engineer", 10.5, "open")


def test_other_organizations_and_candidates_cannot_edit_or_decide(client, db, world):
    mine, other = world
    edit(client, mine, job_title="Staff Engineer")
    (request,) = requests(db, mine)
    for role in ("admin", "hr", "technical"):
        reply = client.patch(url(mine), json={"job_title": "x"}, headers=other.headers[role])
        assert reply.status_code == 404
    reply = client.patch(url(mine), json={"job_title": "x"}, headers=mine.headers["candidate"])
    assert reply.status_code == 401
    decide = f"{BASE}/admin/requests/{request.id}/reject"
    assert client.patch(decide, json={"status": "reject"}, headers=other.headers["admin"]).status_code == 404
    for role in ("hr", "technical"):
        assert client.patch(decide, json={"status": "reject"}, headers=mine.headers[role]).status_code == 401
    review = f"{BASE}/recruiter/requests/{request.id}/review"
    reply = client.patch(review, json={"status": "approved"}, headers=other.headers["technical"])
    assert reply.status_code == 404
    assert live(db, mine).job_title == "Backend Engineer"
