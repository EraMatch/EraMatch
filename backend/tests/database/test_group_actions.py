"""The old group page uses the same rules and shows the same verdict."""
import csv
import io

import pytest
from sqlalchemy import func, select

from app.core.exceptions import BadRequestException
from app.models import CandidateApplication, Offer
from app.schemas.group import AcceptanceCriteriaUpdate, HoldResolveAction
from app.services import results

pytestmark = pytest.mark.asyncio


async def test_65_and_70_read_the_same_everywhere(world):
    people = {65: await world.person(65), 70: await world.person(70)}
    service = world.service()
    listed = {i["application_id"]: i for i in (await results.list_results(world.db, world.group, "assessment"))["items"]}
    stage = {i.application_id: i for i in (await service.get_stage_monitoring(world.group.id, "assessment")).candidates}
    matrix = {i.application_id: i for i in await service._get_candidates_progress_data(world.group.id)}
    table = list(csv.DictReader(io.StringIO(await service.export_group_csv(world.group.id))))
    by_mail = {r["Email"]: r for r in table}
    for score, meets in ((65, False), (70, True)):
        person = people[score]
        assert listed[person.id]["verdict"] == ("meets" if meets else "below")
        assert stage[person.id].meets_criteria is meets
        assert matrix[person.id].meets_criteria is meets
        assert (await world.progress(person)).passed is meets
        assert by_mail[person.profile.email]["Meets Criteria"] == ("Yes" if meets else "No")
        details = await service.get_candidate_details(person.profile.id)
        assert details.Scores.Assessment == score


async def test_ungraded_is_never_shown_as_zero(world):
    zero, none = await world.person(0), await world.person()
    await world.fail(none)
    service = world.service()
    matrix = {i.application_id: i for i in await service._get_candidates_progress_data(world.group.id)}
    assert (matrix[zero.id].assessment.score, matrix[zero.id].verdict) == (0, "fail")
    assert (matrix[none.id].assessment.score, matrix[none.id].verdict) == (None, "not_graded")
    assert (await service.get_candidate_details(none.profile.id)).Scores.Assessment is None
    assert (await service.get_candidate_details(zero.profile.id)).Scores.Assessment == 0


async def test_averages_are_empty_when_nothing_is_graded(world):
    person = await world.person()
    await world.fail(person)
    service = world.service()
    assert (await service.get_group_stats(world.group.id)).technical_assessment.avg_score is None
    assert (await service.get_stage_monitoring(world.group.id, "assessment")).avg_score is None
    await world.grade(person.app, 0)
    await world.db.commit()
    assert (await service.get_group_stats(world.group.id)).technical_assessment.avg_score == 0
    assert (await service.get_stage_monitoring(world.group.id, "assessment")).avg_score == 0


async def test_bulk_progress_touches_only_the_selection(world):
    one, two, other = [await world.person(90) for _ in range(3)]
    service = world.service()
    await service.bulk_progress(world.group.id, [one.id], "progress", "assessment")
    await service.bulk_progress(world.group.id, [two.id], "progress", "assessment")
    assert [(await world.progress(p)).decision for p in (one, two, other)] == ["advanced", "advanced", "undecided"]
    assert await world.status(other) == "screening"


async def test_bulk_progress_refuses_ungraded_people(world):
    person = await world.person()
    await world.fail(person)
    with pytest.raises(BadRequestException):
        await world.service().bulk_progress(world.group.id, [person.id], "progress", "assessment", "please")


async def test_only_advanced_people_are_invited(world, outbox):
    advanced, held, rejected, open_ = [await world.person(90) for _ in range(4)]
    service = world.service()
    await service.bulk_progress(world.group.id, [advanced.id], "progress", "assessment")
    await service.bulk_progress(world.group.id, [held.id], "hold", "assessment")
    await service.bulk_progress(world.group.id, [rejected.id], "reject", "assessment", "no")
    await service.close_stage(world.group.id, "assessment")
    outbox.clear()
    done = await service.start_stage(world.group.id, "ai_interview")
    sent = done["invitations_sent"] if isinstance(done, dict) else done.invitations_sent
    assert (sent, [to for to, _ in outbox]) == (1, [advanced.profile.email])
    assert (await world.progress(advanced, "ai_interview")).status == "unlocked"
    for person in (held, rejected, open_):
        assert await world.progress(person, "ai_interview") is None


async def test_held_people_can_come_back(world):
    person = await world.person(90)
    service = world.service()
    await service.bulk_progress(world.group.id, [person.id], "hold", "assessment")
    assert await world.status(person) == "holded"
    await service.resolve_held_candidates(
        world.group.id, [HoldResolveAction(application_id=person.id, action="reactivate")]
    )
    assert (await world.status(person), (await world.progress(person)).decision) == ("screening", "undecided")


async def test_criteria_are_saved(world, sessions):
    await world.person(65)
    await world.service().update_acceptance_criteria(
        world.group.id, AcceptanceCriteriaUpdate(minimum_technical_score=55)
    )
    # a second change of the same json used to be lost
    await world.service().update_acceptance_criteria(
        world.group.id, AcceptanceCriteriaUpdate(minimum_technical_score=60)
    )
    async with sessions() as fresh:
        marks = {}
        for kind, stage in world.stages.items():
            marks[kind] = await results.stage_pass_mark(fresh, await fresh.get(type(stage), stage.stage_id))
    assert marks == {"assessment": 60, "ai_interview": 60, "live_interview": 50}


async def test_an_offer_needs_the_last_stage(world):
    early = await world.person(90)
    ready = await world.person(80, stage="live_interview")
    service = world.service()
    with pytest.raises(BadRequestException):
        await service.send_offers(world.group.id, [early.id], "Offer", "Hello")
    ready_id = ready.id
    await service.send_offers(world.group.id, [ready_id], "Offer", "Hello")
    count = await world.db.scalar(select(func.count()).select_from(Offer).where(Offer.application_id == ready_id))
    app = await world.db.get(CandidateApplication, ready_id)
    assert (count, app.status) == (1, "offered")


async def test_closing_from_the_old_page_rejects_nobody(world, outbox):
    person = await world.person()
    done = await world.service().close_stage(world.group.id, "assessment")
    assert (done["auto_failed_count"], done["not_completed_count"]) == (0, 1)
    p = await world.progress(person)
    assert (p.score, p.decision, await world.status(person), outbox) == (None, "undecided", "screening", [])


async def test_archive_rejects_through_the_history(world, outbox):
    person = await world.person(90)
    for kind in world.stages:
        await world.set_state(kind, "closed")
    await world.service().archive_group(world.group.id, True)
    assert (await world.progress(person)).decision == "rejected"
    assert await world.status(person) == "rejected"
    assert [e.reason for e in await world.events(person, "decision")] == ["group archived"]
    assert [to for to, _ in outbox] == [person.profile.email]


async def test_a_status_can_not_be_set_around_the_rules(world):
    from app.schemas.candidate import ApplicationUpdate
    from app.services.recruiter import RecruiterService

    person = await world.person()
    with pytest.raises(BadRequestException):
        await RecruiterService(world.db, world.hr).update_application_status(
            person.id, ApplicationUpdate(status="hired")
        )
    assert await world.status(person) == "screening"


async def test_candidate_home_hides_an_unsent_decision(world):
    from app.services.candidates.dashboard import CandidateDashboardService

    person = await world.person(30)
    await results.decide(world.db, world.hr, world.group, "assessment", [person.id], "rejected", "no")
    await world.db.commit()

    async def home():
        return await CandidateDashboardService(world.db).get_home(person.profile.id)

    before = await home()
    assert before["application"]["status"] == "screening"
    await results.send_outcomes(world.db, world.hr, world.group, "assessment", [person.id])
    await world.db.commit()
    after = await home()
    assert after["application"]["status"] == "rejected"
