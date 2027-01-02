"""The rules for results: ai grades, people decide, and a failure is never a score."""
from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from app.core.exceptions import ForbiddenException, NotFoundException
from app.models import Hire, Offer
from app.services import results
from app.services.results import ResultsError

pytestmark = pytest.mark.asyncio


async def decide(world, people, decision, reason=None, user=None, stage="assessment"):
    changed = await results.decide(
        world.db, user or world.hr, world.group, stage, [p.id for p in people], decision, reason
    )
    await world.db.commit()
    return changed


async def refused(world, code, call):
    with pytest.raises(ResultsError) as error:
        await call
    # a commit, not a rollback: a refused call must have changed nothing by itself
    await world.db.commit()
    assert error.value.code == code
    return error.value


# ── decisions ────────────────────────────────────────────────────────────────


async def test_two_batches_in_a_row_leave_everyone_else_alone(world):
    first, second, third = [await world.person(90) for _ in range(3)]
    await decide(world, [first], "advanced")
    assert (await world.progress(second)).decision == "undecided"
    await decide(world, [second], "advanced")
    assert [(await world.progress(p)).decision for p in (first, second, third)] == [
        "advanced",
        "advanced",
        "undecided",
    ]
    assert await world.status(third) == "screening"
    assert await world.progress(third, "ai_interview") is None


async def test_late_grading_does_not_undo_a_rejection(world):
    person = await world.person(40)
    await decide(world, [person], "rejected", "missed the basics")
    await world.grade(person.app, 95)
    await world.db.commit()
    p = await world.progress(person)
    assert (p.decision, float(p.ai_score)) == ("rejected", 95.0)
    assert await world.status(person) == "rejected"


@pytest.mark.parametrize("status", ["grading_failed", "needs_review"])
async def test_ungraded_people_can_not_advance_even_with_a_reason(world, status):
    good, bad = await world.person(90), await world.person()
    await world.fail(bad, status=status)
    error = await refused(
        world,
        "no_score",
        results.decide(world.db, world.hr, world.group, "assessment", [good.id, bad.id], "advanced", "please"),
    )
    assert error.application_ids == [bad.id]
    # all or nothing
    assert (await world.progress(good)).decision == "undecided"


async def test_a_reason_is_needed_below_the_mark_and_for_a_rejection(world):
    low, high = await world.person(60), await world.person(90)
    args = (world.db, world.hr, world.group, "assessment")
    assert (await refused(world, "reason_required", results.decide(*args, [low.id], "advanced"))).application_ids == [
        low.id
    ]
    await refused(world, "reason_required", results.decide(*args, [high.id], "rejected", "  "))
    await decide(world, [low], "advanced", "strong portfolio")
    assert (await world.progress(low)).decision_reason == "strong portfolio"


async def test_who_may_decide(world):
    person = await world.person(90)
    for user in (world.tech, world.other_hr):
        with pytest.raises(ForbiddenException):
            await decide(world, [person], "advanced", user=user)
    assert await decide(world, [person], "advanced", user=world.admin) == 1


async def test_a_technical_recruiter_can_correct_a_score(world):
    person = await world.person(40)
    args = (world.db, world.tech, world.group, "assessment", person.id)
    await refused(world, "reason_required", results.override_score(*args, 80, ""))
    await refused(world, "invalid_score", results.override_score(*args, 101, "typo"))
    await results.override_score(*args, 80, "the second answer is right")
    await world.db.commit()
    p = await world.progress(person)
    assert (float(p.ai_score), float(p.human_score), float(p.score), p.passed) == (40, 80, 80, True)
    await world.grade(person.app, 10)
    assert results.effective_score(await world.progress(person)) == 80


@pytest.mark.parametrize("before", ["needs_review", "grading_failed"])
async def test_a_manual_score_keeps_the_trace_of_the_failure(world, before):
    person = await world.person()
    await world.fail(person, status=before)
    await results.override_score(world.db, world.tech, world.group, "assessment", person.id, 75, "graded by hand")
    await world.db.commit()
    moves = [(e.from_value, e.to_value) for e in await world.events(person, "grading_status")]
    assert (before, "graded") in moves


async def test_a_stage_reset_keeps_the_history(world):
    person = await world.person()
    await world.fail(person)
    await results.reset_attempt(world.db, world.hr, person.id, "assessment")
    await world.db.commit()
    moves = [(e.from_value, e.to_value) for e in await world.events(person, "grading_status")]
    assert moves[-2:] == [("not_started", "grading_failed"), ("grading_failed", "not_started")]


async def test_a_decided_attempt_can_not_be_reset(world):
    person = await world.person(90)
    await decide(world, [person], "advanced")
    await refused(world, "already_decided", results.reset_attempt(world.db, world.hr, person.id, "assessment"))


async def test_grading_meta_is_kept_as_given(world):
    person = await world.person()
    meta = {"language": "ar", "model": "m", "unasked": ["Testing"]}
    await results.record_grading(
        world.db, person.id, world.stages["assessment"].stage_id, "graded", 70, meta=meta
    )
    await world.db.commit()
    assert (await world.progress(person)).grading_meta == meta


async def test_only_graded_work_has_a_score(world):
    person = await world.person()
    stage_id = world.stages["assessment"].stage_id
    for status, score in (("grading_failed", 50), ("graded", None), ("graded", float("nan")), ("graded", 120)):
        with pytest.raises(ValueError):
            await results.record_grading(world.db, person.id, stage_id, status, score)


# ── undo and sending ─────────────────────────────────────────────────────────


async def test_undo_until_the_decision_is_sent(world, outbox):
    person = await world.person(90)
    await decide(world, [person], "advanced")
    await results.undo(world.db, world.hr, world.group, "assessment", [person.id])
    await world.db.commit()
    assert (await world.progress(person)).decision == "undecided"
    assert await world.progress(person, "ai_interview") is None

    await decide(world, [person], "rejected", "changed my mind")
    changed, mails = await results.send_outcomes(world.db, world.hr, world.group, "assessment", [person.id])
    await world.db.commit()
    assert (changed, len(mails)) == (1, 1)
    await refused(world, "already_sent", results.undo(world.db, world.hr, world.group, "assessment", [person.id]))


async def test_no_undo_after_the_next_stage_started(world):
    person = await world.person(90)
    await decide(world, [person], "advanced")
    await results.mark_started(world.db, person.id, world.stages["ai_interview"].stage_id)
    await world.db.commit()
    await refused(
        world, "next_stage_started", results.undo(world.db, world.hr, world.group, "assessment", [person.id])
    )


async def test_a_hold_is_never_sent(world):
    person = await world.person(90)
    await decide(world, [person], "held")
    await refused(
        world, "held_not_sent", results.send_outcomes(world.db, world.hr, world.group, "assessment", [person.id])
    )


async def test_people_enter_a_running_stage_only_when_the_decision_is_sent(world):
    await world.set_state("ai_interview", "active")
    person = await world.person(90)
    await decide(world, [person], "advanced")
    assert (await world.progress(person, "ai_interview")).status == "locked"
    await results.send_outcomes(world.db, world.hr, world.group, "assessment", [person.id])
    await world.db.commit()
    assert (await world.progress(person, "ai_interview")).status == "unlocked"


# ── close, extend, retry, pass mark ──────────────────────────────────────────


async def test_close_gives_no_score_and_no_decision(world):
    idle, done = await world.person(), await world.person(80)
    rows, _ = await results.close_stage(world.db, world.hr, world.group, "assessment", preview=False)
    await world.db.commit()
    assert [r.app.id for r in rows] == [idle.id]
    p = await world.progress(idle)
    assert (p.grading_status, p.score, p.passed, p.decision) == ("not_completed", None, None, "undecided")
    assert await world.status(idle) == "screening"
    assert (await world.progress(done)).grading_status == "graded"
    # work that arrives after the close changes nothing
    await results.record_grading(world.db, idle.id, world.stages["assessment"].stage_id, "graded", 90)
    assert (await world.progress(idle)).ai_score is None


async def test_more_time_reopens_only_that_person_and_ends(world):
    one, two = await world.person(), await world.person()
    await results.close_stage(world.db, world.hr, world.group, "assessment", preview=False)
    await results.extend(world.db, world.hr, world.group, "assessment", [one.id], 24)
    await world.db.commit()
    p = await world.progress(one)
    assert (p.status, p.grading_status) == ("unlocked", "not_started")
    assert (await world.progress(two)).grading_status == "not_completed"

    p.extended_until = results.now() - timedelta(minutes=1)
    await world.db.commit()
    assert await results.expire_extensions(world.db, world.group, world.stages["assessment"]) == 1
    assert (await world.progress(one)).grading_status == "not_completed"


async def test_retry_only_failed_work(world):
    failed, fine = await world.person(), await world.person(80)
    (await world.progress(failed)).session_id = uuid4()
    await world.db.commit()
    await world.fail(failed)
    await refused(world, "nothing_to_retry", results.retry(world.db, world.hr, world.group, "assessment", [fine.id]))
    jobs = await results.retry(world.db, world.tech, world.group, "assessment", [failed.id])
    await world.db.commit()
    assert len(jobs) == 1 and (await world.progress(failed)).grading_status == "grading"


async def test_pass_mark_is_saved_and_decided_people_keep_theirs(world, sessions):
    decided, waiting = await world.person(65), await world.person(65)
    await decide(world, [decided], "advanced", "good talk")
    await results.set_pass_mark(world.db, world.hr, world.group, "assessment", 60)
    await world.db.commit()
    async with sessions() as fresh:
        stage = await fresh.get(type(world.stages["assessment"]), world.stages["assessment"].stage_id)
        assert await results.stage_pass_mark(fresh, stage) == 60
    assert results.verdict(await world.progress(waiting)) == "meets"
    assert results.verdict(await world.progress(decided)) == "below"


async def test_default_pass_marks(world):
    marks = {k: await results.stage_pass_mark(world.db, s) for k, s in world.stages.items()}
    assert marks == {"assessment": 70, "ai_interview": 70, "live_interview": 50}


async def test_combined_score_needs_weights_and_every_stage(world):
    person = await world.person(80)
    item = (await results.list_results(world.db, world.group, "assessment"))["items"][0]
    assert item["combined_score"] is None
    await results.set_weights(world.db, world.hr, world.group, {"assessment": 1, "live_interview": 3})
    item = (await results.list_results(world.db, world.group, "assessment"))["items"][0]
    assert (item["combined_score"], item["missing_stages"]) == (None, ["live_interview"])
    from app.models import CandidateStageProgress

    await world.add(CandidateStageProgress(application_id=person.id, stage_id=world.stages["live_interview"].stage_id))
    await world.grade(person.app, 40, "live_interview")
    item = (await results.list_results(world.db, world.group, "assessment"))["items"][0]
    assert (item["combined_score"], item["missing_stages"]) == (50.0, [])


# ── offers ───────────────────────────────────────────────────────────────────


async def offer_for(world):
    person = await world.person(90)
    offer = await results.create_offer(world.db, world.hr, person.app)
    person.app.status = "offered"
    await world.db.commit()
    return person, offer


async def test_hired_creates_one_hire(world):
    person, offer = await offer_for(world)
    await refused(world, "offer_not_accepted", results.mark_hired(world.db, world.hr, world.group, offer.id))
    await results.respond_offer(world.db, person.profile, offer.id, True)
    for _ in range(2):
        await results.mark_hired(world.db, world.hr, world.group, offer.id)
        await world.db.commit()
    count = await world.db.scalar(select(func.count()).select_from(Hire).where(Hire.application_id == person.id))
    assert (count, await world.status(person)) == (1, "hired")


async def test_an_offer_is_answered_once_and_only_by_its_candidate(world):
    person, offer = await offer_for(world)
    stranger = await world.person()
    with pytest.raises(NotFoundException):
        await results.respond_offer(world.db, stranger.profile, offer.id, True)
    await results.respond_offer(world.db, person.profile, offer.id, False, "too far")
    await world.db.commit()
    await refused(world, "offer_closed", results.respond_offer(world.db, person.profile, offer.id, True))


async def test_an_offer_expires_after_seven_days(world):
    person, offer = await offer_for(world)
    assert timedelta(days=6, hours=23) < offer.expires_at - results.now() <= timedelta(days=7)
    offer.expires_at = results.now() - timedelta(seconds=1)
    await world.db.commit()
    with pytest.raises(ResultsError):
        await results.respond_offer(world.db, person.profile, offer.id, True)
    await world.db.commit()
    assert (await world.db.get(Offer, offer.id)).status == "expired"


@pytest.mark.parametrize("status", ["sent", "failed", "not_configured"])
async def test_the_email_log_keeps_what_really_happened(world, monkeypatch, status):
    from app.models import EmailLog

    async def send(*args):
        return status

    person = await world.person(90)
    await decide(world, [person], "rejected", "below the mark")
    _, mails = await results.send_outcomes(world.db, world.hr, world.group, "assessment", [person.id])
    await world.db.commit()
    log = await world.db.get(EmailLog, mails[0].log_id)
    assert (log.status, log.sent_at) == ("queued", None)

    monkeypatch.setattr(results.EmailService, "send_email_async", staticmethod(send))
    await results.deliver(mails)
    await world.db.refresh(log)
    assert log.status == status and bool(log.sent_at) == (status == "sent")
