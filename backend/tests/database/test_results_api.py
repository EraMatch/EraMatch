"""The shapes the review screen and the candidate page read."""
import pytest

from app.services import results
from tests.database.conftest import World

pytestmark = pytest.mark.asyncio


def url(world, path=""):
    return f"/recruiter/groups/{world.group.id}/results{path}"


async def test_results_cover_everyone_in_the_stage(world, api):
    await world.person(90)
    await world.fail(await world.person())
    await world.person()
    async with api(world.hr) as client:
        body = (await client.get(url(world), params={"stage": "assessment"})).json()
    assert body["stage"] == "assessment" and body["pass_mark"] == 70
    assert body["counts"] == {"needs_you": 1, "ready": 1, "decided": 0, "not_completed": 0}
    assert sorted(i["grading_status"] for i in body["items"]) == ["graded", "grading_failed", "not_started"]
    assert {i["verdict"] for i in body["items"]} == {"meets", "not_graded"}


async def test_a_broken_rule_is_a_422_with_the_people(world, api):
    good, bad = await world.person(90), await world.person()
    await world.fail(bad)
    async with api(world.hr) as client:
        response = await client.post(
            url(world, "/decisions"),
            json={"stage": "assessment", "application_ids": [str(good.id), str(bad.id)], "decision": "advanced"},
        )
        assert response.status_code == 422
        assert response.json()["detail"]["code"] == "no_score"
        assert response.json()["detail"]["application_ids"] == [str(bad.id)]
        response = await client.post(
            url(world, "/decisions"),
            json={"stage": "assessment", "application_ids": [str(good.id)], "decision": "advanced"},
        )
        assert response.json()["changed"] == 1 and response.json()["items"][0]["can_undo"] is True


async def test_close_preview_changes_nothing(world, api):
    idle = await world.person(name="Idle Person")
    await world.person(80)
    async with api(world.hr) as client:
        body = (await client.post(url(world, "/close"), json={"stage": "assessment", "preview": True})).json()
    assert body["unfinished"] == [{"application_id": str(idle.id), "name": "Idle Person"}]
    assert (await world.progress(idle)).grading_status == "not_started"
    await world.db.refresh(world.stages["assessment"])
    assert world.stages["assessment"].state == "active"


async def test_history_is_newest_first_with_names(world, api):
    person = await world.person(90)
    await results.decide(world.db, world.hr, world.group, "assessment", [person.id], "advanced")
    await world.db.commit()
    async with api(world.hr) as client:
        items = (await client.get(url(world, f"/history/{person.id}"))).json()["items"]
    assert (items[0]["type"], items[0]["to_value"], items[0]["actor_name"]) == ("decision", "advanced", "Hr User")
    times = [i["created_at"] for i in items]
    assert times == sorted(times, reverse=True)
    assert any(i["actor_type"] == "ai" and i["actor_name"] is None for i in items)
    assert {"id", "application_id", "stage_id", "from_value", "reason", "actor_id"} <= set(items[0])


async def test_candidate_sees_nothing_before_it_is_sent(world, api):
    person = await world.person(30)

    async def outcome():
        async with api(candidate=person.profile) as client:
            return (await client.get("/candidate/outcomes")).json()[0]

    assert (await outcome())["state"] == "under_review"
    await results.decide(world.db, world.hr, world.group, "assessment", [person.id], "held")
    await world.db.commit()
    assert (await outcome())["state"] == "under_review"
    await results.decide(world.db, world.hr, world.group, "assessment", [person.id], "rejected", "secret note")
    await world.db.commit()
    before = await outcome()
    assert before["state"] == "under_review" and "secret" not in str(before)
    await results.send_outcomes(world.db, world.hr, world.group, "assessment", [person.id])
    await world.db.commit()
    assert (await outcome())["state"] == "not_selected"


async def test_an_offer_carries_its_id_and_expiry(world, api):
    person = await world.person(90)
    offer = await results.create_offer(world.db, world.hr, person.app)
    await world.db.commit()
    async with api(candidate=person.profile) as client:
        out = (await client.get("/candidate/outcomes")).json()[0]
        assert (out["state"], out["offer_id"]) == ("offer", str(offer.id))
        assert out["expires_at"]
        answer = await client.post(f"/candidate/offers/{offer.id}/respond", json={"accept": True})
        assert answer.json()["offer_status"] == "accepted"
        again = await client.post(f"/candidate/offers/{offer.id}/respond", json={"accept": False})
        assert again.status_code == 422


async def test_a_declined_offer_does_not_ask_again(world, api):
    person = await world.person(90)
    offer = await results.create_offer(world.db, world.hr, person.app)
    await world.db.commit()
    async with api(candidate=person.profile) as client:
        answer = (await client.post(f"/candidate/offers/{offer.id}/respond", json={"accept": False})).json()
    assert (answer["offer_status"], answer["next_step"]) == ("declined", "You declined this offer")


async def test_another_organization_gets_404(world, db, api):
    person = await world.person(90)
    other = await World(db).build()
    body = {"stage": "assessment", "application_ids": [str(person.id)], "decision": "advanced"}
    async with api(other.admin) as client:
        assert (await client.get(url(world), params={"stage": "assessment"})).status_code == 404
        assert (await client.post(url(world, "/decisions"), json=body)).status_code == 404
        assert (await client.get(url(world, f"/history/{person.id}"))).status_code == 404
        # a person of another group is not in this one
        assert (await client.post(url(other, "/decisions"), json=body)).status_code == 422


async def test_the_review_reason_is_for_recruiters_only(world, api):
    person, plain = await world.person(), await world.person(80)
    await results.record_grading(
        world.db,
        person.id,
        world.stages["assessment"].stage_id,
        "needs_review",
        error="needs a person",
        meta={"review_reason": "checks_not_approved"},
    )
    await world.db.commit()
    async with api(world.hr) as client:
        items = (await client.get(url(world), params={"stage": "assessment"})).json()["items"]
    assert {i["application_id"]: i["review_reason"] for i in items} == {
        str(person.id): "checks_not_approved",
        str(plain.id): None,
    }
    details = await world.service().get_candidate_details(person.profile.id)
    assert details.review_reason == "checks_not_approved"
    async with api(candidate=person.profile) as client:
        response = await client.get("/candidate/outcomes")
    assert "review_reason" not in response.text and "checks_not_approved" not in response.text
