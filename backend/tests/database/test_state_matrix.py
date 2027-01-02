"""
Every result state against every decision for every stage type, then random sequences.

The expected answer is written here as a table, not read from the code.
"""
import random

import pytest
from sqlalchemy import select, text

from app.models import ApplicationEvent, CandidateApplication, CandidateStageProgress
from app.services import results
from app.services.results import ResultsError

pytestmark = pytest.mark.asyncio

STAGES = ("assessment", "ai_interview", "live_interview")
ACTIONS = ("advanced", "held", "rejected", "undo")
OK = None
NO_SCORE = {"advanced": ("no_score", "no_score")}
# state -> action -> (answer without a reason, answer with a reason)
COMMON = {"held": (OK, OK), "rejected": ("reason_required", OK), "undo": ("not_decided", "not_decided")}
STATES = {
    "not_started": NO_SCORE,
    "in_progress": NO_SCORE,
    "grading": NO_SCORE,
    "needs_review": NO_SCORE,
    "grading_failed": NO_SCORE,
    "not_completed": NO_SCORE,
    "above": {"advanced": (OK, OK)},
    "below": {"advanced": ("reason_required", OK)},
    "scored_by_a_person": {"advanced": (OK, OK)},
}
CASES = [(stage, state, action) for stage in STAGES for state in STATES for action in ACTIONS]


def test_there_are_108_cases():
    assert len(CASES) == 108


async def reach(world, state, stage):
    person = await world.person(stage=stage)
    stage_id = world.stages[stage].stage_id
    if state == "in_progress":
        await results.mark_started(world.db, person.id, stage_id)
    elif state in ("grading", "needs_review", "grading_failed"):
        await results.record_grading(world.db, person.id, stage_id, state)
    elif state in ("above", "below"):
        await world.grade(person.app, 90 if state == "above" else 20, stage)
    elif state == "scored_by_a_person":
        await results.record_grading(world.db, person.id, stage_id, "grading_failed", error="service down")
        await results.override_score(world.db, world.hr, world.group, stage, person.id, 90, "read by hand")
    elif state == "not_completed":
        before = world.stages[stage].state
        await results.close_stage(world.db, world.hr, world.group, stage, preview=False)
        world.stages[stage].state = before
    await world.db.commit()
    return person


async def snapshot(world):
    """Everything a decision may write, for the organization of this test."""
    own = "select application_id from candidate_applications where organization_id = :org"
    found = []
    for table, where in (
        ("candidate_applications", "organization_id = :org"),
        ("candidate_pipeline_progress", f"application_id in ({own})"),
        ("application_events", "organization_id = :org"),
        ("pipeline_transitions", "organization_id = :org"),
        ("notifications", "organization_id = :org"),
        ("email_logs", "organization_id = :org"),
        ("offers", "organization_id = :org"),
        ("group_pipeline_stages", "organization_id = :org"),
    ):
        rows = await world.db.execute(
            text(f"select to_jsonb(t)::text from {table} t where {where}"), {"org": world.org.id}
        )
        found += [(table, line) for (line,) in rows]
    return sorted(found)


async def act(world, person, stage, action, reason):
    """The refusal code, or nothing if it worked. Always commits, so a refusal that wrote something is seen."""
    try:
        if action == "undo":
            await results.undo(world.db, world.hr, world.group, stage, [person.id], reason)
        else:
            await results.decide(world.db, world.hr, world.group, stage, [person.id], action, reason)
        code = None
    except ResultsError as error:
        code = error.code
    await world.db.commit()
    return code


@pytest.mark.parametrize("stage,state,action", CASES)
async def test_every_state_and_decision(world, stage, state, action):
    person = await reach(world, state, stage)
    bystander = await reach(world, state, stage)
    expected = {**COMMON, **STATES[state]}[action]
    at_start = await snapshot(world)

    for reason, answer in zip((None, "a clear reason"), expected):
        before = await snapshot(world)
        assert await act(world, person, stage, action, reason) == answer
        if answer is not OK:
            assert await snapshot(world) == before, "a refused action changed something"
            continue
        assert (await world.progress(person, stage)).decision == action
        assert (await world.progress(bystander, stage)).decision == "undecided"
        assert await act(world, person, stage, "undo", None) is None
        history = {"application_events", "pipeline_transitions"}
        now = [row for row in await snapshot(world) if row[0] not in history]
        assert now == [row for row in at_start if row[0] not in history], "undo did not bring everything back"


# ── random sequences ─────────────────────────────────────────────────────────

STATUS = {"undecided": "screening", "advanced": "screening", "held": "holded", "rejected": "rejected"}


async def check(world, people, sent):
    """What must be true after any sequence of actions."""
    names = {stage.stage_id: name for name, stage in world.stages.items()}
    ids = [person.id for person in people]

    async def load(model, column):
        query = select(model).where(column.in_(ids)).execution_options(populate_existing=True)
        return (await world.db.execute(query)).scalars().all()

    progress = await load(CandidateStageProgress, CandidateStageProgress.application_id)
    events = sorted(await load(ApplicationEvent, ApplicationEvent.application_id), key=lambda e: e.created_at)
    status = {app.id: app.status for app in await load(CandidateApplication, CandidateApplication.id)}
    for person in people:
        mine = [p for p in progress if p.application_id == person.id]
        rows = {names[p.stage_id]: p for p in mine}
        assert len(mine) == len(rows), "two rows for one stage"
        reached = [s for s in STAGES if s in rows]
        assert reached == list(STAGES[: len(reached)]), "a stage was skipped"
        for stage, p in rows.items():
            score = results.effective_score(p)
            assert (None if p.score is None else float(p.score)) == score
            assert p.passed == (None if score is None else score >= float(p.pass_mark))
            assert p.grading_status != "graded" or score is not None
            assert p.human_score is not None or p.ai_score is None or p.grading_status == "graded"
            assert (p.decision == "undecided") == (p.decision_by is None) == (p.decision_at is None)
            assert p.decision != "rejected" or p.decision_reason
            assert p.decision_sent_at is None or p.decision in ("advanced", "rejected")
            key = (person.id, stage)
            if p.decision_sent_at is not None:
                assert sent.setdefault(key, p.decision) == p.decision, "a sent decision changed"
            assert key not in sent or p.decision_sent_at is not None
            told = [
                e.to_value
                for e in events
                if (e.application_id, e.stage_id) == (person.id, p.stage_id) and e.type.startswith("decision")
            ]
            assert (told[-1] if told else "undecided") == p.decision, "the history does not match"
            following = STAGES[STAGES.index(stage) + 1 :]
            assert (following[:1] == () or following[0] not in rows) or p.decision == "advanced"
        assert status[person.id] == STATUS[rows[reached[-1]].decision]


@pytest.mark.parametrize("seed", range(15))
async def test_random_sequences_keep_the_rules(world, seed):
    dice = random.Random(seed)
    people = [await world.person() for _ in range(3)]
    if dice.random() < 0.7:
        await world.set_state("ai_interview", "active")
    if dice.random() < 0.5:
        await world.set_state("live_interview", "active")
    db, group, hr = world.db, world.group, world.hr
    sent, log, done = {}, [], 0

    for _ in range(40):
        person, stage = dice.choice(people), dice.choice(STAGES)
        row = await world.progress(person, stage)
        if row is None:
            stage, row = "assessment", await world.progress(person)
        stage_id, reason = world.stages[stage].stage_id, dice.choice([None, "because"])
        action = dice.choice(
            ["start", "grade", "grade", "fail", "advanced", "advanced", "held", "rejected", "undo", "send", "send",
             "retry", "extend", "close", "score", "mark", "reset"]
        )
        log.append((action, stage, people.index(person), reason))
        before = await snapshot(world)
        ids = [p.id for p in people if p is person or (dice.random() < 0.3 and await world.progress(p, stage))]
        try:
            if action == "start" and row.status != "locked":
                await results.mark_started(db, person.id, stage_id)
            elif action == "grade" and row.status != "locked":
                await results.record_grading(db, person.id, stage_id, "graded", dice.choice([10, 69.99, 70, 95]))
            elif action == "fail" and row.status != "locked":
                await results.record_grading(db, person.id, stage_id, dice.choice(["grading_failed", "needs_review"]))
            elif action in ("advanced", "held", "rejected"):
                await results.decide(db, hr, group, stage, ids, action, reason)
            elif action == "undo":
                await results.undo(db, hr, group, stage, ids, reason)
            elif action == "send":
                await results.send_outcomes(db, hr, group, stage, ids)
            elif action == "retry":
                await results.retry(db, hr, group, stage, ids)
            elif action == "extend":
                await results.extend(db, hr, group, stage, ids, 24)
            elif action == "close" and dice.random() < 0.3:
                await results.close_stage(db, hr, group, stage, preview=False)
            elif action == "score":
                await results.override_score(db, hr, group, stage, person.id, dice.choice([30, 80]), reason)
            elif action == "mark":
                await results.set_pass_mark(db, hr, group, stage, dice.choice([40, 70, 90]))
            elif action == "reset":
                await results.reset_attempt(db, hr, person.id, stage)
            await db.commit()
            done += 1
        except ResultsError:
            await db.commit()
            assert await snapshot(world) == before, f"a refused action changed something: {log}"
        try:
            await check(world, people, sent)
        except AssertionError as error:
            raise AssertionError(f"{error}\nafter {log}") from error
    assert done > 10
