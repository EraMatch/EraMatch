import ast
import copy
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


@pytest.mark.parametrize("profile,candidates", [("story", 15), ("states", 108), ("demo", 55), ("volume", 1000)])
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
        code = spec["code"]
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
    assert written == {"result_columns": ["decision"], "events": 0}
    assert decided == sum(r["decision"] == "rejected" for r in story.results.values()) > 0


def test_cv_layouts(story):
    fitz = pytest.importorskip("fitz")
    cv = next(c for c in story.cvs if c["story"] == "strong")

    def read(layout, language="en"):
        return fitz.open(stream=files.cv_pdf(cv["parsed"], language, layout), filetype="pdf")[0]

    assert "Delta Pay" in read("single").get_text() and "Delta Pay" in read("two_column").get_text()
    scanned = read("scanned")
    assert scanned.get_text().strip() == "" and scanned.get_images()
    assert any("؀" <= ch <= "ۿ" or "ﭐ" <= ch <= "﻿" for ch in read("single", "ar").get_text())
