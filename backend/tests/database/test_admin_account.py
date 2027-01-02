"""The organization admin signs in as the organization, so no user row can be linked to what they do."""
import pytest

from app.api.v1 import consent, grading_checks
from app.schemas.questions import QuestionBankCreateRequest
from app.services import results
from app.services.grading import store
from app.services.questions import QuestionService

pytestmark = pytest.mark.asyncio

CHECKS = [{"text": f"check {i}", "weight": 1} for i in range(1, 5)]


async def test_the_admin_can_score_decide_offer_and_hire(world):
    person = await world.person(40)
    args = (world.db, world.admin, world.group, "assessment")
    await results.override_score(*args, person.id, 90, "checked again")
    assert await results.decide(*args, [person.id], "advanced") == 1
    offer = await results.create_offer(world.db, world.admin, person.app)
    offer.status = "accepted"
    await results.mark_hired(world.db, world.admin, world.group, offer.id)
    await world.db.commit()
    p = await world.progress(person)
    assert (float(p.score), p.decision, p.decision_by) == (90, "advanced", None)
    events = await results.history(world.db, world.group, person.id)
    assert {e["actor_name"] for e in events if e["type"] == "hired"} == {"Organization admin"}


async def test_the_admin_can_approve_checks_and_change_retention(world):
    request = grading_checks.GenerateChecksRequest(question_text="why an index?", checks=CHECKS)
    draft = await grading_checks.generate_checks(request, world.admin, world.db)
    approved = await grading_checks.approve_checks(
        draft["check_set_id"], grading_checks.ApproveChecksRequest(), world.admin, world.db
    )
    assert approved["status"] == "approved"
    saved = await consent.update_retention(consent.RetentionUpdate(days=90, enabled=False), world.admin, world.db)
    assert saved.days == 90


@pytest.mark.parametrize("who", ["admin", "tech"])
async def test_approving_an_essay_in_the_bank_also_lets_it_be_graded(world, who):
    checks = [{"check": c["text"], "weight": 0.25} for c in CHECKS]
    data = QuestionBankCreateRequest(text="explain an index", type="Essay", rubricYesNoChecks=checks)
    created = await QuestionService(world.db, getattr(world, who)).create_question(data)
    assert created.status == "approved"
    used = await store.approved_checks(world.db, world.org.id, "explain an index")
    assert [c["text"] for c in used.checks] == [c["text"] for c in CHECKS]
