"""consistency rules every generated record has to pass."""

import re
from uuid import UUID

from sqlmodel import SQLModel

import app.models  # noqa: F401  registers the tables

from . import expected, people
from .core import ANCHOR, cv_sentences, similarity
from .generate import SIMILARITY_LIMIT

FUTURE_FIELDS = {"expires_at"}


def run(ds) -> list[str]:
    problems: list[str] = []
    for rule in (_emails, _references, _organizations, _cvs, _originality, _github, _transcripts, _consent, _results):
        problems += rule(ds)
    return problems + expected.compare(ds)


def _emails(ds):
    out, seen = [], set()
    for table, column in (("organization_users", "email"), ("candidate_profiles", "email"), ("organizations", "admin_email")):
        for row in ds.rows.get(table, []):
            value = row[column]
            if not value.endswith("example.com"):
                out.append(f"real looking email {value}")
            if (table, value) in seen:
                out.append(f"duplicate email {value}")
            seen.add((table, value))
    names = [r["username"] for r in ds.rows.get("candidate_profiles", [])]
    if len(names) != len(set(names)):
        out.append("duplicate candidate usernames")
    return out


def _references(ds):
    out = []
    tables = SQLModel.metadata.tables
    have = {}
    for name, rows in ds.rows.items():
        for fk in tables[name].foreign_keys:
            target = fk.column.table.name
            key = (target, fk.column.name)
            if key not in have:
                have[key] = {r[fk.column.name] for r in ds.rows.get(target, [])}
            for row in rows:
                value = row.get(fk.parent.name)
                if value is not None and value not in have[key]:
                    out.append(f"{name}.{fk.parent.name} points at a missing {target}")
    return out


def _organizations(ds):
    apps = {a["application_id"]: a["organization_id"] for a in ds.rows.get("candidate_applications", [])}
    owners = {}
    for table, key in (("positions", "position_id"), ("candidate_groups", "group_id"),
                       ("candidate_profiles", "candidate_id"), ("group_pipeline_stages", "stage_id")):
        owners[key] = {r[key]: r["organization_id"] for r in ds.rows.get(table, [])}
    out = []
    for name, rows in ds.rows.items():
        for row in rows:
            org = row.get("organization_id")
            app_id = row.get("application_id")
            if org and app_id in apps and apps[app_id] != org:
                out.append(f"{name} crosses organizations")
            for key, lookup in owners.items():
                if org and row.get(key) in lookup and lookup[row[key]] != org:
                    out.append(f"{name}.{key} crosses organizations")
    return out


def _cvs(ds):
    out = []
    profiles = {p["candidate_id"]: p for p in ds.rows.get("candidate_profiles", [])}
    positions = {p["position_id"]: p for p in ds.rows.get("positions", [])}
    analyses = {a["application_id"]: a for a in ds.rows.get("cv_analysis", [])}
    for app in ds.rows.get("candidate_applications", []):
        cv, person = analyses[app["application_id"]], profiles[app["candidate_id"]]
        parsed, name = cv["parsed_data"], person["full_name"]
        if (parsed["name"], parsed["email"], parsed["github"]) != (name, person["email"], person["github_url"]):
            out.append(f"{name}: cv and application disagree")
        graduated = parsed["education"][0]["year"]
        months = 0
        for job in parsed["work_history"]:
            start_year, start_month = map(int, job["start_date"].split("-"))
            end_year, end_month = map(int, (job["end_date"] or ANCHOR.strftime("%Y-%m")).split("-"))
            months += (end_year - start_year) * 12 + end_month - start_month
            if start_year < graduated and "Intern" not in job["title"]:
                out.append(f"{name}: full time job before graduating")
            if (start_year, start_month) > (end_year, end_month):
                out.append(f"{name}: job ends before it starts")
        if abs(float(cv["experience_years"]) - months / 12) > 0.06:
            out.append(f"{name}: experience does not match work history")
        if not set(parsed["skills"]) <= set(positions[app["position_id"]]["required_skills"]):
            out.append(f"{name}: skills outside the position")
    return out


def closest(ds) -> tuple[float, float]:
    """highest and average share of identical cv lines between two people."""
    sets = [cv_sentences(c["parsed"]) for c in ds.cvs]
    scores = [similarity(a, b) for i, a in enumerate(sets) for b in sets[i + 1:]]
    return (max(scores), sum(scores) / len(scores)) if scores else (0.0, 0.0)


def _originality(ds):
    """small sets: no line in two cvs. large sets: nobody is a near copy. states are fixtures."""
    if ds.profile in ("story", "demo"):
        seen, out = {}, []
        for cv in ds.cvs:
            for line in cv_sentences(cv["parsed"]):
                if line in seen:
                    out.append(f"same line in two cvs ({seen[line]}, {cv['path']}): {line}")
                seen[line] = cv["path"]
        return out
    if ds.profile == "volume" and closest(ds)[0] > SIMILARITY_LIMIT:
        return [f"two cvs share {closest(ds)[0]:.0%} of their lines"]
    return []


def _consent(ds):
    agreed = {c["candidate_id"] for c in ds.consents}
    owner = {a["application_id"]: a["candidate_id"] for a in ds.rows.get("candidate_applications", [])}
    story = {r["application_id"]: r["story"] for r in ds.records}
    out = []
    for p in ds.rows.get("candidate_pipeline_progress", []):
        missing = owner[p["application_id"]] not in agreed
        if p["started_at"] and missing:
            out.append(f"progress {p['progress_id']}: recorded without consent")
    if ds.profile in ("story", "demo"):
        refused = [a for a, key in story.items() if key == "no_consent"]
        if not refused or any(owner[UUID(a)] in agreed for a in refused):
            out.append("the no consent case is missing")
    return out


def _github(ds):
    out = []
    for person in ds.rows.get("candidate_profiles", []):
        url = person["github_url"]
        if url and not url.endswith("-emdemo"):
            out.append(f"{person['full_name']}: github handle could be a real one")
        if url and url.rsplit("/", 1)[-1] not in ds.github:
            out.append(f"{person['full_name']}: github account missing")
    for login, account in ds.github.items():
        for repo in account["repos"]:
            for commit in repo["commits"]:
                if not repo["fork"] and commit["date"] < account["created_at"]:
                    out.append(f"{login}/{repo['name']}: commit older than the account")
                if commit["date"] > ANCHOR.strftime("%Y-%m-%dT%H:%M:%SZ"):
                    out.append(f"{login}/{repo['name']}: commit in the future")
    return out


def _transcripts(ds):
    """nobody talks about an employer their cv does not list."""
    out = []
    history = {a["application_id"]: {j["company"] for j in a["work_history"]} for a in ds.rows.get("cv_analysis", [])}
    sessions = {s["session_id"]: s["application_id"] for s in ds.rows.get("ongoing_interviews", [])}
    pattern = re.compile("|".join(map(re.escape, people.COMPANIES)))
    for row in ds.rows.get("interview_responses", []):
        for company in pattern.findall(row["transcript"] or ""):
            if company not in history[sessions[row["session_id"]]]:
                out.append(f"transcript mentions {company}, not on the cv")
    return out


def _results(ds):
    out = []
    for name, rows in ds.rows.items():
        for row in rows:
            for column, value in row.items():
                if column.endswith("_at") and column not in FUTURE_FIELDS and value and value > ANCHOR:
                    out.append(f"{name}.{column} is in the future")
    order = {s["stage_id"]: s["stage_order"] for s in ds.rows.get("group_pipeline_stages", [])}
    stages = {s["stage_id"]: s for s in ds.rows.get("group_pipeline_stages", [])}
    if ds.profile != "states":  # that one is a fixture of combinations
        groups: dict = {}
        for s in stages.values():
            groups.setdefault(s["group_id"], []).append(s["state"])
        out += [f"group {g}: more than one open stage" for g, states in groups.items() if states.count("active") > 1]
        for p in ds.rows.get("candidate_pipeline_progress", []):
            stage, extended = stages[p["stage_id"]], ds.results[str(p["progress_id"])].get("extended_until")
            if stage["state"] == "not_started" or (
                stage["state"] == "closed" and not extended
                and (p["completed_at"] or ANCHOR) > stage["closed_at"]
            ):
                out.append(f"progress {p['progress_id']}: working in a stage that is not open")
    reached: dict = {}
    for p in ds.rows.get("candidate_pipeline_progress", []):
        result = ds.results[str(p["progress_id"])]
        where = f"progress {p['progress_id']}"
        times = [t for t in (p["unlocked_at"], p["started_at"], p["completed_at"]) if t]
        if times != sorted(times):
            out.append(f"{where}: timestamps out of order")
        if result["grading_status"] != "graded" and result["ai_score"] is not None:
            out.append(f"{where}: score without grading")
        score = result["human_score"] if result["human_score"] is not None else result["ai_score"]
        if (None if p["score"] is None else float(p["score"])) != score:
            out.append(f"{where}: legacy score differs")
        decision, reason = result["decision"], result["decision_reason"]
        if decision == "advanced" and (score is None or (score < result["pass_mark"] and not reason)):
            out.append(f"{where}: advanced without what the rules require")
        if decision == "rejected" and not reason:
            out.append(f"{where}: rejected without a reason")
        if result["decision_sent_at"] and decision not in ("advanced", "rejected"):
            out.append(f"{where}: sent without a sendable decision")
        reached.setdefault(p["application_id"], {})[order[p["stage_id"]]] = decision
    for app_id, stages in reached.items():
        for number in stages:
            if number > 1 and stages.get(number - 1) != "advanced":
                out.append(f"application {app_id}: stage {number} without passing the one before")
    return out
