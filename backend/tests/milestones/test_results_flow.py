"""
Grade, review, override, decide, undo and send: what recruiters do and what the candidate is told.
"""
from uuid import uuid4

import pytest

from app.models import AIInterviewConfig, ProctoringFlag

pytestmark = pytest.mark.asyncio

STAGE = "assessment"


async def outcome(portal, headers) -> str:
    """The one state the candidate portal shows. No page of theirs carries a score."""
    listed = (await portal.call(headers, "get", "/candidate/outcomes")).json()
    home = (await portal.call(headers, "get", "/candidate/home")).text
    for hidden in ("ai_score", "human_score", "decision_reason", "secret reason", "pass_mark"):
        assert hidden not in home and hidden not in str(listed)
    return listed[0]["state"]


async def items(portal, stage=STAGE) -> dict:
    body = (await portal.call("hr", "get", f"{portal.results}?stage={stage}")).json()
    return {r["name"]: r for r in body["items"]}


def body(people, **extra) -> dict:
    return {"stage": STAGE, "application_ids": [str(p.id) for p in people], **extra}


async def ai_interview_ready(world):
    config = await world.add(
        AIInterviewConfig(organization_id=world.org.id, title="interview", interview_type="recorded", questions={})
    )
    world.stages["ai_interview"].config_id = config.config_id
    await world.db.commit()


async def test_the_candidate_sees_exactly_what_was_sent(portal, outbox):
    w = portal.world
    ann, bob, cat, dan = [
        await w.person(score, name=name) for name, score in (("ann", 90), ("bob", 80), ("cat", 40), ("dan", 55))
    ]
    seen = {p.id: await portal.candidate(p) for p in (ann, bob, cat, dan)}
    decisions, send, undo = (f"{portal.results}/{x}" for x in ("decisions", "send", "undo"))

    # a second batch leaves the first one alone, from the old page too
    await portal.call("hr", "post", decisions, json=body([ann], decision="advanced"))
    await portal.call(
        "hr", "post", f"/recruiter/groups/{w.group.id}/candidates/bulk-progress",
        json={"application_ids": [str(bob.id)], "action": "progress", "current_stage_type": STAGE},
    )
    found = await items(portal)
    assert [found[n]["decision"] for n in ("ann", "bob", "cat", "dan")] == ["advanced", "advanced", "undecided", "undecided"]
    assert await w.status(ann) == "screening" and await w.status(cat) == "screening"

    # below the mark needs a reason, so does a rejection
    for decision in ("advanced", "rejected"):
        refused = await portal.call("hr", "post", decisions, expect=422, json=body([cat], decision=decision))
        assert refused.json()["detail"]["code"] == "reason_required"
    await portal.call("hr", "post", decisions, json=body([cat], decision="rejected", reason="secret reason"))
    await portal.call("admin", "post", decisions, json=body([dan], decision="held", reason="secret reason"))

    # grading that arrives late changes the score, never the decision
    await w.grade(cat.app, 99)
    await w.db.commit()
    found = await items(portal)
    assert (found["cat"]["decision"], found["cat"]["ai_score"]) == ("rejected", 99)
    assert await w.status(cat) == "rejected"

    for p in (ann, bob, cat, dan):
        assert await outcome(portal, seen[p.id]) == "under_review"
    assert not outbox

    # undo and decide again before anything is sent
    undone = await portal.call("hr", "post", undo, json=body([ann]))
    assert undone.json()["items"][0]["decision"] == "undecided"
    await portal.call("admin", "post", decisions, json=body([ann], decision="advanced"))

    refused = await portal.call("hr", "post", send, expect=422, json=body([ann, dan]))
    assert refused.json()["detail"]["code"] == "held_not_sent"
    assert not outbox and await outcome(portal, seen[ann.id]) == "under_review"

    await portal.call("admin", "post", send, json=body([ann, cat]))
    assert sorted(to for to, _ in outbox) == sorted([ann.profile.email, cat.profile.email])
    assert [await outcome(portal, seen[p.id]) for p in (ann, bob, cat, dan)] == [
        "next_stage", "under_review", "not_selected", "under_review",
    ]
    for p in (ann, cat):
        refused = await portal.call("admin", "post", undo, expect=422, json=body([p]))
        assert refused.json()["detail"]["code"] == "already_sent"

    # only people who were advanced are invited to the next stage
    await portal.call("hr", "post", f"{portal.results}/close", json={"stage": STAGE, "preview": False})
    await ai_interview_ready(w)
    outbox.clear()
    started = await portal.call(
        "admin", "post", f"/recruiter/groups/{w.group.id}/stages/start", json={"stage": "ai_interview"}
    )
    assert started.json()["invitations_sent"] == 2
    assert sorted(to for to, _ in outbox) == sorted([ann.profile.email, bob.profile.email])
    # for bob the invitation is how he hears, the others learn nothing new
    assert [await outcome(portal, seen[p.id]) for p in (bob, cat, dan)] == ["next_stage", "not_selected", "under_review"]
    assert set(await items(portal, "ai_interview")) == {"ann", "bob"}
    assert await w.progress(cat, "ai_interview") is None and await w.progress(dan, "ai_interview") is None

    history = (await portal.call("hr", "get", f"{portal.results}/history/{ann.id}")).json()["items"]
    assert {"decision", "decision_undone", "outcome_sent", "ai_score"} <= {h["type"] for h in history}


async def test_one_score_reads_the_same_on_every_screen(portal):
    w = portal.world
    near = await w.person(65, name="near")
    blank = await w.person(name="blank")
    group = f"/recruiter/groups/{w.group.id}"

    async def screens(person):
        item = (await items(portal))[person.profile.full_name]
        rows = (await portal.call("hr", "get", f"{group}/candidates/progress")).json()["candidates"]
        row = next(r for r in rows if r["application_id"] == str(person.id))
        monitor = (await portal.call("hr", "get", f"{group}/assessments/monitoring")).json()
        seen = next(r for r in monitor["candidates"] if r["application_id"] == str(person.id))
        return item, row, seen

    for mark, verdict, passed in ((60, "meets", True), (70, "below", False)):
        # the old settings screen: the new mark has to survive the next request
        await portal.call("hr", "put", f"{group}/acceptance-criteria", json={"minimum_technical_score": mark})
        item, row, seen = await screens(near)
        assert (item["verdict"], item["pass_mark"]) == (verdict, mark)
        assert (row["assessment"]["passed"], row["meets_criteria"]) == (passed, passed)
        assert (seen["meets_criteria"], seen["score"]) == (passed, 65)

        item, row, seen = await screens(blank)
        assert (item["verdict"], item["effective_score"], item["pass_mark"]) == ("not_graded", None, mark)
        assert (row["assessment"]["score"], row["assessment"]["passed"], row["meets_criteria"]) == (None, None, False)
        assert row["verdict"] in ("not_graded", "pending")
        assert (seen["score"], seen["meets_criteria"]) == (None, False)


async def test_the_total_counts_every_weighted_stage_and_names_the_missing_ones(portal):
    w = portal.world
    person = await w.person(90, name="whole")
    await portal.call("hr", "put", f"{portal.results}/weights", json={"weights": {"assessment": 1, "ai_interview": 3}})
    item = (await items(portal))["whole"]
    assert (item["combined_score"], item["missing_stages"]) == (None, ["ai_interview"])

    await portal.call("hr", "post", f"{portal.results}/decisions", json=body([person], decision="advanced"))
    await w.grade(person.app, 50, "ai_interview")
    await w.db.commit()
    item = (await items(portal))["whole"]
    assert (item["combined_score"], item["missing_stages"]) == (60, [])
    rows = (await portal.call("hr", "get", f"/recruiter/groups/{w.group.id}/candidates/progress")).json()["candidates"]
    assert rows[0]["combined_score"] == 60


async def test_closing_a_stage_fails_nobody(portal):
    w = portal.world
    done = await w.person(90, name="done")
    slow = await w.person(name="slow")
    close = f"{portal.results}/close"
    preview = await portal.call("hr", "post", close, json={"stage": STAGE})
    assert [p["name"] for p in preview.json()["unfinished"]] == ["slow"]
    assert (await w.progress(slow)).grading_status == "not_started"

    await portal.call("hr", "post", f"/recruiter/groups/{w.group.id}/stages/close", json={"stage": STAGE})
    p = await w.progress(slow)
    assert (p.grading_status, p.score, p.passed, p.ai_score, p.decision) == ("not_completed", None, None, None, "undecided")
    assert await w.status(slow) == "screening"
    found = await items(portal)
    assert found["slow"]["verdict"] == "not_graded" and found["done"]["effective_score"] == 90
    assert (await w.progress(done)).grading_status == "graded"


async def test_one_paste_is_not_confirmed_cheating_on_any_screen(portal):
    w = portal.world
    person = await w.person(90)
    await w.add(
        ProctoringFlag(
            application_id=person.id, session_id=uuid4(), session_type="assessment", organization_id=w.org.id,
            timestamp_seconds=10, event_type="paste", severity="low",
        )
    )
    await w.db.commit()
    group = f"/recruiter/groups/{w.group.id}"
    monitor = (await portal.call("hr", "get", f"{group}/assessments/monitoring")).json()
    decided = (await portal.call("hr", "get", f"{group}/integrity/decisions?stage=assessment")).json()
    assert monitor["candidates"][0]["integrity_verdict"] == "monitoring"
    assert [c["decision"] for c in decided["candidates"]] == ["monitoring"]
    assert decided["summary"]["confirmed_cheating"] == 0
