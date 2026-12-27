"""Who can reach what, with the tokens people really hold."""
from uuid import uuid4

import pytest

pytestmark = pytest.mark.asyncio

STAFF = ("admin", "hr", "tech")


async def test_every_role_on_the_routes_that_matter(portal):
    w = portal.world
    person = await w.person(90)
    invited = await portal.candidate(person)
    group = f"/recruiter/groups/{w.group.id}"
    stage = {"stage": "assessment"}
    routes = {
        # path: the staff who may read it
        group: STAFF,
        f"{group}/candidates/progress": STAFF,
        f"{portal.results}?stage=assessment": STAFF,
        f"{portal.results}/history/{person.id}": STAFF,
        f"{portal.results}/evidence/{person.id}?stage=assessment": STAFF,
        f"{group}/offers": STAFF,
        "/recruiter/analytics": STAFF,
        "/analytics/today": STAFF,
        "/analytics/admin": ("admin",),
        "/admin/settings": ("admin",),
        "/admin/retention": ("admin",),
    }
    for path, allowed in routes.items():
        for who in STAFF:
            response = await portal.call(who, "get", path, expect=None)
            if who in allowed:
                assert response.status_code == 200, f"{who} {path}: {response.text[:200]}"
            else:
                assert response.status_code in (401, 403), f"{who} {path}: {response.status_code}"
        for who in (invited, {}):
            response = await portal.call(who, "get", path, expect=None)
            assert response.status_code in (401, 403, 422), f"not staff {path}: {response.status_code}"
    for who in (*STAFF, {}):
        response = await portal.call(who, "get", "/candidate/outcomes", expect=None)
        assert response.status_code in (401, 403, 422), f"{who} reads candidate pages"
    await portal.call(invited, "get", "/candidate/outcomes")

    # deciding is for the assigned hr and the admin, correcting a score also for a technical recruiter
    decide = {**stage, "application_ids": [str(person.id)], "decision": "advanced"}
    for who in ("tech", "other_hr"):
        await portal.call(who, "post", f"{portal.results}/decisions", expect=403, json=decide)
    for who in (invited, {}):
        response = await portal.call(who, "post", f"{portal.results}/decisions", expect=None, json=decide)
        assert response.status_code in (401, 403, 422)
    assert (await w.progress(person)).decision == "undecided"
    score = {**stage, "application_id": str(person.id), "score": 80, "reason": "read the answers"}
    await portal.call("tech", "post", f"{portal.results}/score", json=score)
    await portal.call("admin", "post", f"{portal.results}/score", json={**score, "score": 85})
    await portal.call("admin", "post", f"{portal.results}/decisions", json=decide)


async def test_another_organization_gets_404_and_changes_nothing(portal, elsewhere):
    w = portal.world
    person = await w.person(90)
    await w.person()
    group = f"/recruiter/groups/{w.group.id}"
    one = {"stage": "assessment", "application_ids": [str(person.id)]}
    ids = [str(person.id)]
    attempts = [
        ("get", group, None),
        ("get", f"{group}/candidates/progress", None),
        ("get", f"{group}/stats", None),
        ("get", f"{group}/activity", None),
        ("get", f"{group}/integrity/decisions", None),
        ("get", f"{portal.results}?stage=assessment", None),
        ("get", f"{portal.results}/history/{person.id}", None),
        ("get", f"{portal.results}/evidence/{person.id}?stage=assessment", None),
        ("get", f"{group}/offers", None),
        ("get", f"/recruiter/groups/{w.group.id}/analysis", None),
        ("get", f"/recruiter/groups/{w.group.id}/technical-ai", None),
        ("get", f"/recruiter/groups/{w.group.id}/risks", None),
        ("post", f"{portal.results}/decisions", {**one, "decision": "rejected", "reason": "no"}),
        ("post", f"{portal.results}/score", {"stage": "assessment", "application_id": ids[0], "score": 1, "reason": "no"}),
        ("post", f"{portal.results}/close", {"stage": "assessment", "preview": False}),
        ("put", f"{portal.results}/pass-mark", {"stage": "assessment", "value": 99}),
        ("put", f"{portal.results}/weights", {"weights": {"assessment": 1}}),
        ("post", f"{group}/stages/close", {"stage": "assessment"}),
        ("post", f"{group}/stages/start", {"stage": "assessment"}),
        ("post", f"{group}/candidates/bulk-progress",
         {"application_ids": ids, "action": "reject", "current_stage_type": "assessment"}),
        ("post", f"{group}/candidates/held/resolve", {"actions": [{"application_id": ids[0], "action": "reject"}]}),
        ("post", f"{group}/offers/send", {"application_ids": ids, "email_subject": "s", "email_body": "b"}),
        ("post", f"{group}/reset-stages", None),
        ("put", f"{group}/acceptance-criteria", {"minimum_technical_score": 1}),
    ]
    for method, path, body in attempts:
        for who in ("admin", "hr"):
            response = await elsewhere.call(who, method, path, expect=None, json=body)
            assert response.status_code == 404, f"other {who} {method} {path}: {response.status_code} {response.text[:200]}"
    # their own group does not reach into ours either
    for method, path, body in (
        ("post", f"{elsewhere.results}/decisions", {**one, "decision": "rejected", "reason": "no"}),
        ("post", f"{elsewhere.results}/send", one),
    ):
        response = await elsewhere.call("hr", method, path, expect=None, json=body)
        assert response.status_code in (404, 422), response.text
    for name in ("analytics/today", "recruiter/analytics"):
        assert person.profile.full_name not in (await elsewhere.call("admin", "get", f"/{name}")).text

    p = await w.progress(person)
    assert (p.decision, p.human_score, float(p.ai_score), float(p.pass_mark)) == ("undecided", None, 90, 70)
    assert await w.status(person) == "screening"
    await w.db.refresh(w.stages["assessment"])
    assert w.stages["assessment"].state == "active"


async def test_dashboards_load_for_every_role_once_a_stage_started(portal):
    """Started stages carry naive utc times, which once broke the dashboard."""
    w = portal.world
    w.position.assigned_tech_id = w.tech.id
    await w.set_state("assessment", "not_started")
    person = await w.person()
    started = await portal.call(
        "hr", "post", f"/recruiter/groups/{w.group.id}/stages/start", json={"stage": "assessment"}
    )
    assert started.json()["invitations_sent"] == 1
    assert (await w.progress(person)).status == "unlocked"

    for who in STAFF:
        dashboard = (await portal.call(who, "get", "/recruiter/analytics")).json()
        assert dashboard["overview"]["totalCandidates"] == 1, who
        assert dashboard["recentActivity"], who
        assert [s["count"] for s in dashboard["candidatesByStage"]] == [1], who
        await portal.call(who, "get", "/analytics/today")
        await portal.call(who, "get", f"/analytics/position?position_id={w.position.id}")
        await portal.call(who, "get", "/analytics/ai-quality")
    await portal.call("admin", "get", "/analytics/admin")
    await portal.call("hr", "get", f"/analytics/position?position_id={uuid4()}", expect=404)
