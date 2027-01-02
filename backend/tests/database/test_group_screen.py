"""What the group review screen asks of the old group routes."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from app.core.exceptions import BadRequestException, ForbiddenException, NotFoundException
from app.models import CandidateApplication, LiV2Session
from app.schemas.group import CandidateNoteCreate, GroupDeleteRequest, GroupUpdateRequest, ScheduleInterviewRequest

pytestmark = pytest.mark.asyncio


async def test_notes_are_read_back_in_order(world):
    person = await world.person(90)
    service = world.service(world.tech)
    for text in ("first", "second"):
        await service.add_candidate_note(CandidateNoteCreate(application_id=person.id, content=text))
    notes = await world.service().list_candidate_notes(person.id)
    assert [(n["content"], n["author_name"]) for n in notes] == [("first", "Technical User"), ("second", "Technical User")]


async def test_notes_of_another_organization_are_not_readable(world, sessions):
    person = await world.person(90)
    service = world.service()
    service.org_id = world.tech.id
    with pytest.raises(NotFoundException):
        await service.list_candidate_notes(person.id)


async def test_deleting_with_rejection_needs_a_decider_and_is_recorded(world):
    person = await world.person(90)
    with pytest.raises(ForbiddenException):
        await world.service(world.tech).delete_group(world.group.id, GroupDeleteRequest(action="reject"))
    await world.service().delete_group(world.group.id, GroupDeleteRequest(action="reject"))
    progress = await world.progress(person)
    assert (progress.decision, progress.decision_reason) == ("rejected", "group deleted")
    assert await world.status(person) == "rejected"
    assert await world.events(person, "decision")


async def test_archiving_leaves_a_withdrawn_person_alone(world):
    person, gone = await world.person(90), await world.person(90)
    gone.app.status = "withdrawn"
    for stage in world.stages.values():
        stage.state = "closed"
    await world.db.commit()
    done = await world.service().archive_group(world.group.id, True)
    assert done == {"rejected_count": 1}
    assert (await world.status(person), await world.status(gone)) == ("rejected", "withdrawn")


WHEN = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(days=3)


def booking(person):
    return ScheduleInterviewRequest(application_id=person.id, scheduled_at=WHEN, time_zone="Africa/Cairo", meeting_link="https://meet.example.com/a")


async def test_a_live_interview_is_not_opened_for_someone_held(world):
    person = await world.person(90, stage="live_interview")
    await frozen_setup(world)
    await world.service().bulk_progress(world.group.id, [person.id], "hold", "live_interview")
    with pytest.raises(BadRequestException):
        await world.service().schedule_live_interview(world.group.id, booking(person))


async def test_opening_twice_keeps_one_session(world):
    person = await world.person(90, stage="live_interview")
    await frozen_setup(world)
    service = world.service()
    first = await service.schedule_live_interview(world.group.id, booking(person))
    again = await service.schedule_live_interview(world.group.id, booking(person))
    count = await world.db.scalar(
        select(func.count()).select_from(LiV2Session).where(LiV2Session.application_id == person.id)
    )
    assert (again["session_id"], count) == (first["session_id"], 1)


async def frozen_setup(world):
    from app.models import LiV2Bank, LiV2Rubric

    ids = {"group_id": world.group.id, "organization_id": world.org.id, "state": "frozen"}
    rubric = await world.add(LiV2Rubric(**ids))
    await world.add(LiV2Bank(rubric_id=rubric.id, **ids))
    await world.db.commit()


@pytest.mark.parametrize("who", ["tech", "other_hr"])
async def test_only_a_decider_can_change_or_remove_the_group(world, who):
    service = world.service(getattr(world, who))
    group = world.group.id
    for call in (
        lambda: service.rename_group(group, "x"),
        lambda: service.update_group(group, GroupUpdateRequest(name="x")),
        lambda: service.archive_group(group, False),
        lambda: service.delete_group(group, GroupDeleteRequest(action="release")),
    ):
        with pytest.raises(ForbiddenException):
            await call()
    assert (await world.service().rename_group(group, "new name")).name == "new name"


async def test_the_interview_time_is_kept_and_can_be_changed(world):
    person = await world.person(90, stage="live_interview")
    await frozen_setup(world)
    service = world.service()
    await service.schedule_live_interview(world.group.id, booking(person))
    later = booking(person).model_copy(update={"scheduled_at": WHEN + timedelta(hours=2)})
    await service.schedule_live_interview(world.group.id, later)
    await service.schedule_live_interview(world.group.id, later)
    saved = (await world.db.execute(select(LiV2Session).where(LiV2Session.application_id == person.id))).scalars().one()
    await world.db.refresh(saved)
    assert saved.scheduled_at == (WHEN + timedelta(hours=2)).replace(tzinfo=None)
    assert (saved.time_zone, saved.meeting_link) == ("Africa/Cairo", "https://meet.example.com/a")
    assert len(await world.events(person, "interview_scheduled")) == 2


@pytest.mark.parametrize("bad", [
    {"scheduled_at": "2020-01-01T10:00:00Z"},
    {"scheduled_at": "2090-01-01T10:00:00"},
    {"time_zone": "Mars/Base"},
    {"meeting_link": "javascript:alert(1)"},
])
async def test_a_bad_interview_plan_is_refused(bad):
    with pytest.raises(ValueError):
        ScheduleInterviewRequest(application_id="50a3ed92-64bb-5ad1-9da8-01fe5dd6b644", **bad)


async def test_nobody_joins_long_before_their_interview(world):
    from app.core.exceptions import BadRequestException
    from app.services.live_interview import token

    person = await world.person(90, stage="live_interview")
    await frozen_setup(world)
    await world.set_state("live_interview", "active")
    await world.service().schedule_live_interview(world.group.id, booking(person))
    app = await world.db.get(CandidateApplication, person.id)
    with pytest.raises(BadRequestException, match="15 minutes before"):
        await token.generate_session_token_service(world.db, person.id, app.candidate_id, app.organization_id)
