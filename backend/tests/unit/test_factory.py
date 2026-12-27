import ast
import copy
import unicodedata
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text

from app.utils.factory import catalog, check, expected, files, results_adapter
from app.utils.factory.generate import NO_SCORE, STATES, build
from app.utils.factory.safety import UnsafeTarget, ensure_safe

LOCAL = "postgresql+asyncpg://u@127.0.0.1:5432/x"
REMOTE = "postgresql+asyncpg://u@db.internal.example.com:5432/x"


@pytest.fixture(scope="module")
def story():
    return build(7, "story")


def _record(ds, story_key, stage="assessment"):
    return next(r for r in ds.records if r["story"] == story_key and r["stage"] == stage)


def test_same_seed_same_checksum(story):
    assert build(7, "story").checksum() == story.checksum()
    assert build(8, "story").checksum() != story.checksum()


@pytest.mark.parametrize("profile,candidates", [("story", 16), ("states", 108), ("demo", 34), ("volume", 1000)])
def test_every_profile_is_consistent(profile, candidates):
    ds = build(7, profile)
    assert len(ds.rows["candidate_profiles"]) == candidates
    assert check.run(ds) == []


def test_three_organizations_and_every_role(story):
    orgs = {o["organization_name"]: o["organization_id"] for o in story.rows["organizations"]}
    assert len(orgs) == 3
    empty = orgs["Blue Reed Studio"]
    assert not [p for p in story.rows["positions"] if p["organization_id"] == empty]
    for org in orgs.values():
        roles = {u["role"] for u in story.rows["organization_users"] if u["organization_id"] == org}
        assert roles == {"admin", "hr", "technical"}
    twins = [c for c in story.rows["candidate_profiles"] if c["full_name"] == "Mahmoud Hassan"]
    assert len({c["organization_id"] for c in twins}) == 2 and len({c["email"] for c in twins}) == 2


def test_rubric_weights_are_whole_percentages(story):
    for rubric in story.rows["li_v2_rubrics"]:
        weights = [d["weight"] for d in rubric["dimensions"]]
        assert all(isinstance(w, int) for w in weights) and sum(weights) == 100


def test_story_outcomes(story):
    assert _record(story, "borderline_on")["score"] == 60
    assert _record(story, "borderline_below")["score"] == 59
    for key, stage, status in (("ai_failure", "assessment", "grading_failed"), ("silent", "ai_interview", "needs_review"),
                               ("noisy_audio", "ai_interview", "needs_review"), ("interrupted", "assessment", "in_progress")):
        record = _record(story, key, stage)
        assert (record["grading_status"], record["score"]) == (status, None), key
    late = story.results[_record(story, "rejected_while_grading")["progress_id"]]
    graded = next(e for e in story.events if e["type"] == "graded"
                  and str(e["application_id"]) == _record(story, "rejected_while_grading")["application_id"])
    assert late["decision"] == "rejected" and late["decision_at"] < graded["created_at"]
    assert _record(story, "prompt_injection")["score"] < catalog.PASS_MARKS["assessment"]


def test_states_cover_every_combination():
    ds = build(7, "states")
    combos = {(c["stage"], c["state"], c["requested_decision"]) for c in ds.cases}
    assert len(ds.cases) == len(combos) == 3 * len(STATES) * 4 == 108
    refused = [c for c in ds.cases if c["must_refuse"]]
    assert len(refused) == 18
    assert all(c["state"] in NO_SCORE and c["requested_decision"] == "advanced" for c in refused)
    assert all(ds.results[c["progress_id"]]["decision"] == "undecided" for c in refused)


def test_check_catches_bad_data(story):
    for break_it, message in (
        (lambda d: d.rows["candidate_profiles"][0].update(email="someone@gmail.com"), "real looking email"),
        (lambda d: next(r for r in d.results.values() if r["ai_score"] is not None).update(ai_score=99), "evidence gives"),
        (lambda d: d.rows["candidate_applications"][0].update(organization_id=d.rows["organizations"][1]["organization_id"]),
         "crosses organizations"),
        (lambda d: d.rows["cv_analysis"][0].update(experience_years=Decimal(30)), "experience does not match"),
    ):
        ds = copy.deepcopy(story)
        break_it(ds)
        assert any(message in p for p in check.run(ds)), message


def test_expected_results_do_not_use_the_generator():
    source = Path(expected.__file__).read_text()
    imported = {n.module for n in ast.walk(ast.parse(source)) if isinstance(n, ast.ImportFrom)}
    assert "generate" not in imported and "from . import catalog\n" in source


def test_code_answers_pass_what_they_claim():
    for spec in catalog.POSITIONS.values():
        code = spec.get("code")
        if not code:
            continue
        for level, (source, claimed) in code["solutions"].items():
            assert expected.passed_cases(source, code["language"], tuple(code["cases"])) == claimed, level


@pytest.mark.parametrize("url,flag,env", [
    (REMOTE, False, {}),
    (REMOTE, True, {}),
    (REMOTE, False, {"FACTORY_NON_PRODUCTION": "1", "FACTORY_PASSWORD": "x"}),
    (REMOTE, True, {"FACTORY_NON_PRODUCTION": "1"}),
    (LOCAL + "?host=db.internal.example.com", False, {}),
    (LOCAL, False, {"APP_ENV": "production"}),
    ("", False, {}),
])
def test_refuses_unsafe_targets(url, flag, env):
    with pytest.raises(UnsafeTarget):
        ensure_safe(url, flag, env)


def test_allows_local_and_marked_remote():
    ensure_safe(LOCAL, False, {})
    ensure_safe(REMOTE, True, {"FACTORY_NON_PRODUCTION": "1", "FACTORY_PASSWORD": "x"})


def test_results_written_only_to_existing_columns(story):
    engine = create_engine("sqlite://")
    with engine.begin() as conn:
        conn.execute(text("create table candidate_pipeline_progress (progress_id text, decision text)"))
        for progress_id in story.results:
            conn.execute(text("insert into candidate_pipeline_progress (progress_id) values (:p)"), {"p": progress_id})
        written = results_adapter.write(conn, story)
        decided = conn.execute(text("select count(*) from candidate_pipeline_progress where decision='rejected'")).scalar()
    assert written == {"result_columns": ["decision"], "events": 0, "consents": 0}
    assert decided == sum(r["decision"] == "rejected" for r in story.results.values()) > 0


def test_cv_layouts(story):
    fitz = pytest.importorskip("fitz")
    pages = {}
    for cv in story.cvs:
        doc = fitz.open(stream=files.cv_pdf(cv), filetype="pdf")
        assert 1 <= len(doc) <= 2, cv["path"]
        pages[cv["story"]] = doc
        for page in list(doc)[:-1]:  # no section title left alone at the foot of a page
            last = unicodedata.normalize("NFKC", page.get_text()).strip().splitlines()[-1].strip().lower()
            assert last not in {w.lower() for w in files.LABELS["en"].values()}, cv["path"]
    assert "Delta Pay" in pages["strong"][0].get_text()
    assert pages["weak"][0].get_text().strip() == "" and pages["weak"][0].get_images()
    assert len({cv["style"] for cv in story.cvs}) >= 5


def test_arabic_and_mixed_cvs_are_written_in_arabic(story):
    arabic = lambda text: sum("\u0600" <= c <= "\u06ff" for c in text) / max(1, sum(c.isalpha() for c in text))
    by_story = {cv["story"]: cv["parsed"] for cv in story.cvs}
    ar = by_story["no_github"]
    assert arabic(ar["summary"]) > 0.9
    assert all(arabic(b) > 0.6 for job in ar["work_history"] for b in job["bullets"])
    mixed = by_story["mixed_language"]
    assert arabic(mixed["summary"]) > 0.4 and any(arabic(b) == 0 for j in mixed["work_history"] for b in j["bullets"])


def test_six_role_families_with_their_own_skills_and_questions():
    specs = list(catalog.POSITIONS.values())
    assert set(catalog.POSITIONS) == {"backend", "frontend", "data", "qa", "devops", "hr"}
    for part in (lambda s: s["essay"]["text"], lambda s: tuple(s["skills"]), lambda s: s["interview"][0]["text"]):
        assert len({part(s) for s in specs}) == 6


def test_no_line_is_shared_between_two_cvs(story):
    assert check.closest(story) == (0.0, 0.0)
    ds = copy.deepcopy(story)
    ds.cvs[1]["parsed"]["summary"] = ds.cvs[0]["parsed"]["summary"]
    assert any("same line in two cvs" in p for p in check.run(ds))


def test_handles_cannot_be_real_accounts():
    ds = build(7, "demo")
    logins = list(ds.github) + [c["login"] for a in ds.github.values() for r in a["repos"]
                                for c in (x["author"] for x in r["commits"])]
    assert all(login.endswith("-emdemo") and len(login) <= 39 for login in logins)
    for cv in ds.cvs:
        assert cv["parsed"]["linkedin"].endswith("-emdemo")
        assert not cv["parsed"]["github"] or cv["parsed"]["github"].endswith("-emdemo")


def test_demo_has_a_funnel_with_hires():
    ds = build(7, "demo")
    assert ds.rows["hires"]
    status = [a["status"] for a in ds.rows["candidate_applications"]]
    assert "hired" in status and "applied" in status and "rejected" in status
    assert len({a["applied_at"].isocalendar()[1] for a in ds.rows["candidate_applications"]}) >= 4


def test_recording_needs_consent(story):
    refused = [w for w in expected.compute(story) if w["recording_upload"] == "refused"]
    keys = {r["story"] for r in story.records if r["progress_id"] in {w["progress_id"] for w in refused}}
    assert keys == {"no_consent"}
    ds = copy.deepcopy(story)
    ds.consents.pop(0)
    assert any("without consent" in p for p in check.run(ds))


def test_consent_is_written_only_when_the_table_exists(story):
    engine = create_engine("sqlite://")
    with engine.begin() as conn:
        conn.execute(text("create table candidate_pipeline_progress (progress_id text)"))
        assert results_adapter.write(conn, story)["consents"] == 0
        conn.execute(text("create table consent_records (version text, accepted_at timestamp)"))
        assert results_adapter.write(conn, story)["consents"] == len(story.consents) > 0


def test_a_group_never_has_two_open_stages():
    ds = build(7, "demo")
    assert not check.run(ds)
    stages = {s["stage_id"]: s for s in ds.rows["group_pipeline_stages"]}
    assert {s["state"] for s in stages.values()} == {"active", "closed", "not_started"}
    unsent = [r for r in ds.results.values() if r["decision"] == "rejected" and not r["decision_sent_at"]]
    assert unsent  # something to send in the demo
    first = next(iter(stages.values()))
    for s in stages.values():
        if s["group_id"] == first["group_id"]:
            s["state"] = "active"
    assert any("more than one open stage" in p for p in check.run(ds))


def test_the_timeline_moves_as_one():
    from datetime import timedelta

    from app.utils.factory.core import ANCHOR, move_to

    ds = build(7, "demo")
    offer = ds.rows["offers"][0]
    sent, start = offer["offered_at"], ds.rows["hires"][0]["start_date"]
    move_to(ds, ANCHOR + timedelta(days=30, hours=5))
    assert offer["offered_at"] - sent == timedelta(days=30) == ds.rows["hires"][0]["start_date"] - start
    assert ds.today == ANCHOR + timedelta(days=30)
