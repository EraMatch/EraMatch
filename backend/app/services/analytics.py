"""
Recruiter and admin analytics.

Rows are loaded once per request, scoped to the caller, and every number is a
list of applications (or a value computed from one), so a number and the people
behind it cannot disagree. Errors are not caught here.
"""
from datetime import date, datetime, time, timedelta, timezone
from math import ceil
from statistics import median
from uuid import UUID

from sqlalchemy import text

from app.core.exceptions import ForbiddenException, NotFoundException

MIN_SAMPLE = 5
STUCK_DAYS = 7
QUIET_DAYS = 14
STAGE_NAMES = {"assessment": "Assessment", "ai_interview": "AI interview", "live_interview": "Live interview"}


def _utc(value):
    """Columns mix naive and aware timestamps, compare them all as naive utc."""
    if isinstance(value, datetime) and value.tzinfo:
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


def _days(start, end):
    return (end - start).total_seconds() / 86400


def _stage_name(stage_type):
    return STAGE_NAMES.get(stage_type, stage_type.replace("_", " ").capitalize())


def _score(row):
    value = row["human_score"] if row["human_score"] is not None else row["ai_score"]
    return None if value is None else float(value)


# ── metrics ──────────────────────────────────────────────────────────────────

def metric(key, label, definition, people=None, *, value=None, unit="count", n=None, note=None, **extra):
    """One number. `people` maps application id to a short note about that row."""
    people = people or {}
    if unit == "count" and value is None:
        value = len(people)
    return {
        "key": key, "label": label, "definition": definition, "value": value, "unit": unit,
        "n": len(people) if n is None else n, "note": note, "_people": people, **extra,
    }


def _too_few(n):
    if n == 0:
        return "no data yet: nothing to measure in this range"
    return f"too few to compare (n={n})"


def rate(key, label, definition, part, whole, **extra):
    n = len(whole)
    enough = n >= MIN_SAMPLE
    return metric(
        key, label, definition, part,
        value=round(100 * len(part) / n, 1) if enough else None,
        unit="percent", n=n, note=f"{len(part)} of {n}" if enough else _too_few(n), **extra,
    )


def middle(key, label, definition, values, *, pick=median, unit="days", **extra):
    """A median (or other pick) over {application_id: number}."""
    n = len(values)
    enough = n >= MIN_SAMPLE
    people = {k: f"{round(v, 1)} {unit}" for k, v in values.items()}
    return metric(
        key, label, definition, people,
        value=round(pick(sorted(values.values())), 1) if enough else None,
        unit=unit, note=None if enough else _too_few(n), **extra,
    )


def p90(ordered):
    """Nearest rank: the value 9 in 10 are at or under."""
    return ordered[ceil(0.9 * len(ordered)) - 1]


def section(key, title, metrics, kind="stats", note=None, **extra):
    return {"key": key, "title": title, "kind": kind, "metrics": metrics, "note": note, **extra}


# ── views ────────────────────────────────────────────────────────────────────

def today_view(data, now):
    """What needs a person now. Not limited by date."""
    apps = data["apps"]
    review, failed, ready, unfinished, unsent, held, stuck = ({} for _ in range(7))
    for row in data["stages"]:
        app_id = row["application_id"]
        stage = _stage_name(row["stage_type"])
        status, decision = row["grading_status"], row["decision"]
        if decision == "undecided":
            target = {"needs_review": review, "grading_failed": failed,
                      "graded": ready, "not_completed": unfinished}.get(status)
            if target is not None:
                target[app_id] = stage
        elif decision == "held":
            held[app_id] = stage
        elif decision in ("advanced", "rejected") and row["decision_sent_at"] is None:
            unsent[app_id] = f"{stage}: {decision}"
        opened = row["started_at"] or row["unlocked_at"]
        if (opened and not row["completed_at"] and status in ("not_started", "in_progress")
                and decision == "undecided" and row["stage_closed_at"] is None
                and _days(opened, now) > STUCK_DAYS):
            stuck[app_id] = f"{stage}: open {int(_days(opened, now))} days"
    for app_id, app in apps.items():
        if app["status"] == "holded":
            held.setdefault(app_id, "on hold")
    flagged = {}
    for flag in data["flags"]:
        if flag["status"] == "pending":
            flagged[flag["application_id"]] = f"{flag['severity']} severity flag"

    rows = [
        metric("needs_review", "Scores to check", "Stages where the two graders did not agree and nobody has decided.", review),
        metric("grading_failed", "Grading failed", "Stages where grading failed, so there is no score.", failed),
        metric("ready", "Ready to decide", "Graded stages with no decision yet.", ready),
        metric("unfinished", "Did not finish", "Closed as not completed, with no decision yet.", unfinished),
        metric("unsent", "Decisions not sent", "Advance or reject decisions the candidate has not been sent.", unsent),
        metric("held", "On hold", "Candidates held for later.", held),
        metric("stuck", "Not moving", f"Stages opened more than {STUCK_DAYS} days ago and not completed.", stuck),
        metric("flags", "Integrity flags", "Candidates with at least one proctoring flag nobody has reviewed.", flagged),
    ]
    return [section("queue", "Waiting for you", rows, "rows")]


def _by_stage(stages):
    """{stage_type: rows}, in pipeline order."""
    grouped = {}
    for row in sorted(stages, key=lambda r: (r["stage_order"], r["stage_type"])):
        grouped.setdefault(row["stage_type"], []).append(row)
    return grouped


def position_view(data):
    apps = data["apps"]
    by_stage = _by_stage(data["stages"])

    def step(key, label, definition, ids, previous):
        item = metric(key, label, definition, {i: "" for i in ids})
        if previous is not None:
            item["note"] = (f"{round(100 * len(ids) / len(previous))}% of the step above"
                            if len(previous) >= MIN_SAMPLE else f"share of the step above: {_too_few(len(previous))}")
        return item

    everyone = set(apps)
    grouped = {i for i, a in apps.items() if a["group_id"]}
    funnel = [
        step("applied", "Applied", "Applications received in the date range.", everyone, None),
        step("grouped", "In a group", "Applications placed in a candidate group.", grouped, everyone),
    ]
    previous = grouped
    for stage, rows in by_stage.items():
        reached = {r["application_id"] for r in rows if r["unlocked_at"] or r["started_at"] or r["completed_at"]}
        advanced = {r["application_id"] for r in rows if r["decision"] == "advanced"}
        name = _stage_name(stage)
        funnel.append(step(f"reached:{stage}", f"{name}: reached", "The stage was opened for the candidate.", reached, previous))
        funnel.append(step(f"advanced:{stage}", f"{name}: advanced", "A person decided to advance the candidate.", advanced, reached))
        previous = advanced
    for key, label, definition, source in (
        ("offered", "Offered", "An offer was created.", data["offers"]),
        ("hired", "Hired", "Recorded as hired.", data["hires"]),
    ):
        ids = {r["application_id"] for r in source}
        funnel.append(step(key, label, definition, ids, previous))
        previous = ids

    timing, spreads = [], []
    for stage, rows in by_stage.items():
        name = _stage_name(stage)
        finish = {r["application_id"]: _days(r["unlocked_at"], r["completed_at"])
                  for r in rows if r["unlocked_at"] and r["completed_at"]}
        waiting = {r["application_id"]: _days(r["completed_at"], r["decision_at"])
                   for r in rows if r["completed_at"] and r["decision_at"]}
        timing += [
            middle(f"finish:{stage}", f"{name}: to finish, median", "Days from the stage opening to the candidate completing it.", finish),
            middle(f"finish90:{stage}", f"{name}: to finish, 9 in 10", "90th percentile of the same days.", finish, pick=p90),
            middle(f"decide:{stage}", f"{name}: to decide, median", "Days from completion to a decision.", waiting),
        ]

        buckets = [{} for _ in range(10)]
        below, missing = {}, {}
        for r in rows:
            score = _score(r)
            app_id = r["application_id"]
            if score is None:
                if r["completed_at"]:
                    missing[app_id] = r["grading_status"].replace("_", " ")
                continue
            buckets[min(max(int(score // 10), 0), 9)][app_id] = f"score {round(score, 1)}"
            if r["pass_mark"] is not None and score < float(r["pass_mark"]):
                below[app_id] = f"score {round(score, 1)}, pass mark {float(r['pass_mark']):g}"
        marks = {float(r["pass_mark"]) for r in rows if r["pass_mark"] is not None and _score(r) is not None}
        definition = "Human score if there is one, otherwise the AI score."
        bars = [metric(f"score:{stage}:{i}", f"{i * 10}-{100 if i == 9 else i * 10 + 9}", definition, people)
                for i, people in enumerate(buckets)]
        scored = sum(len(b) for b in buckets)
        spreads.append(section(
            f"scores:{stage}", f"{name} scores", bars, "histogram",
            note=None if scored else "no data yet: no scored candidates in this stage",
            pass_mark=marks.pop() if len(marks) == 1 else None,
            extra=[
                metric(f"below:{stage}", "Below the pass mark", "Each score compared with the pass mark stored with it.", below),
                metric(f"noscore:{stage}", "Completed without a score", "Completed stages that have neither an AI nor a human score.", missing),
            ],
        ))

    empty = None if by_stage else "no data yet: no candidate has a pipeline stage"
    return [
        section("funnel", "Funnel", funnel, "funnel"),
        section("timing", "Time in stage", timing, note=empty),
        *spreads,
    ]


def admin_view(data, now, start, end):
    apps = data["apps"]
    hired = {r["application_id"]: r["hired_at"] for r in data["hires"]}
    waiting = {}
    for r in data["stages"]:
        if r["decision"] == "undecided" and r["completed_at"] and r["grading_status"] in ("graded", "needs_review", "grading_failed"):
            waiting[r["application_id"]] = _days(r["completed_at"], now)

    at_risk = []
    for position in data["positions"]:
        if position["status"] != "open":
            continue
        mine = {i: a for i, a in apps.items() if a["position_id"] == position["id"]}
        old = _days(position["created_at"], now) > QUIET_DAYS
        reasons = []
        if not mine and old:
            reasons.append(f"no applications after {int(_days(position['created_at'], now))} days")
        elif mine and old and _days(max(a["applied_at"] for a in mine.values()), now) > QUIET_DAYS:
            reasons.append(f"no new application in {QUIET_DAYS} days")
        late = [i for i in mine if waiting.get(i, 0) > STUCK_DAYS]
        if late:
            reasons.append(f"{len(late)} waiting over {STUCK_DAYS} days for a decision")
        if not position["assigned_hr_id"]:
            reasons.append("no HR recruiter assigned")
        if reasons:
            at_risk.append(metric(
                f"risk:{position['id']}", position["title"], "Applications in an open position that has stopped moving.", {i: "" for i in mine},
                note="; ".join(reasons), position_id=str(position["id"]),
            ))
    at_risk.sort(key=lambda m: m["label"])

    in_range = {i: _days(apps[i]["applied_at"], at) for i, at in hired.items() if i in apps and start <= at < end}
    hire_time = middle("time_to_hire", "Time to hire, median",
                       "Days from application to hire, for hires made in the date range.", in_range)

    sources = []
    cohort = {i: a for i, a in apps.items() if start <= a["applied_at"] < end}
    for source in sorted({a["source"] or "not recorded" for a in cohort.values()}):
        all_ids = {i: "" for i, a in cohort.items() if (a["source"] or "not recorded") == source}
        got = {i: "hired" for i in all_ids if i in hired}
        label = source.replace("_", " ")
        sources.append(metric(f"source:{source}", f"{label}: applications", "Applications received in the date range, by how they came in.", all_ids))
        sources.append(rate(f"source_hired:{source}", f"{label}: hired", "Share of those applications now hired.", got, all_ids))

    load = []
    for user in data["users"]:
        field = "assigned_hr_id" if user["role"].lower() == "hr" else "assigned_tech_id"
        open_ids = {p["id"] for p in data["positions"] if p[field] == user["id"] and p["status"] == "open"}
        owned = {p["id"] for p in data["positions"] if p[field] == user["id"]}
        queue = {i: f"waiting {int(d)} days" for i, d in waiting.items() if apps[i]["position_id"] in owned}
        load.append(metric(f"load_positions:{user['id']}", f"{user['name']}: open positions",
                           "Open positions assigned to this person.", value=len(open_ids), n=len(open_ids)))
        load.append(metric(f"load_waiting:{user['id']}", f"{user['name']}: waiting",
                           "Completed stages with no decision, on positions assigned to this person.", queue))

    return [
        section("risk", "Positions at risk", at_risk, "rows",
                note=None if at_risk else "no open position is at risk"),
        section("hiring", "Time to hire", [hire_time]),
        section("sources", "Sources", sources,
                note=None if sources else "no data yet: no applications in this range"),
        section("workload", "Recruiter workload", load,
                note=None if load else "no data yet: no active recruiters"),
    ]


def quality_view(data, start, end):
    rows = [r for r in data["stages"] if r["completed_at"] and start <= r["completed_at"] < end]

    def ids(selected, note=lambda r: _stage_name(r["stage_type"])):
        return {r["application_id"]: note(r) for r in selected}

    finished = [r for r in rows if r["grading_status"] in ("graded", "needs_review", "grading_failed")]
    scored = [r for r in rows if r["ai_score"] is not None]
    changed = [r for r in scored if r["human_score"] is not None]
    overall = [
        rate("failure_rate", "AI failure rate", "Gradings that failed, out of all finished gradings.",
             ids(r for r in finished if r["grading_status"] == "grading_failed"), ids(finished)),
        rate("override_rate", "Override rate", "AI scores a person replaced, out of all AI scores.",
             ids(changed), ids(scored)),
        middle("override_gap", "Size of override, median", "Points between the AI score and the human score, where overridden.",
               {r["application_id"]: abs(float(r["human_score"]) - float(r["ai_score"])) for r in changed}, unit="points"),
    ]

    graded = [r for r in finished if r["grading_status"] != "grading_failed"]
    definition = "Gradings currently sent to a person because the graders did not agree, out of gradings that produced a result."

    def disagreement(prefix, label_of):
        out = []
        for name in sorted({label_of(r) for r in graded}):
            group = [r for r in graded if label_of(r) == name]
            out.append(rate(f"{prefix}:{name}", name, definition,
                            ids(r for r in group if r["grading_status"] == "needs_review"), ids(group)))
        return out

    none = None if graded else "no data yet: no gradings finished in this range"
    return [
        section("overall", "Reliability", overall),
        section("by_stage", "Disagreement by stage", disagreement("stage", lambda r: _stage_name(r["stage_type"])), "bars", note=none),
        section("by_language", "Disagreement by language", disagreement("language", lambda r: r["language"] or "not recorded"), "bars", note=none),
    ]


# ── loading ──────────────────────────────────────────────────────────────────

class AnalyticsService:
    def __init__(self, session, user, now: datetime | None = None):
        self.session = session
        self.user = user
        self.org_id = user.organization_id
        self.role = str(user.role).lower()
        self.now = now or datetime.utcnow()

    async def _rows(self, sql, **params):
        result = await self.session.execute(text(sql), params)
        rows = [dict(r) for r in result.mappings().all()]
        for row in rows:
            for key, value in row.items():
                row[key] = _utc(value)
        return rows

    async def positions(self) -> list[dict]:
        """Positions the caller may see: the organization's for admins, their own for recruiters."""
        sql = """
            SELECT p.position_id AS id, p.job_title AS title, lower(p.status) AS status, p.created_at,
                   p.assigned_hr_id, p.assigned_tech_id
            FROM positions p JOIN projects pr ON pr.project_id = p.project_id
            WHERE p.organization_id = :org AND pr.organization_id = :org
              AND NOT p.is_deleted AND NOT pr.is_deleted
        """
        params = {"org": self.org_id}
        if self.role != "admin":
            column = "assigned_hr_id" if self.role == "hr" else "assigned_tech_id"
            sql += f""" AND (p.{column} = :user OR EXISTS (
                SELECT 1 FROM project_access pa WHERE pa.project_id = pr.project_id AND pa.user_id = :user))"""
            params["user"] = self.user.id
        return await self._rows(sql + " ORDER BY p.job_title", **params)

    async def _load(self, positions, applied_from=None, applied_to=None):
        ids = [p["id"] for p in positions]
        apps = await self._rows(
            """
            SELECT a.application_id AS id, a.candidate_id, a.position_id, a.group_id, a.source,
                   lower(a.status) AS status, a.applied_at, c.full_name AS name
            FROM candidate_applications a JOIN candidate_profiles c ON c.candidate_id = a.candidate_id
            WHERE a.organization_id = :org AND a.position_id = ANY(:positions) AND NOT a.is_deleted
            """,
            org=self.org_id, positions=ids,
        )
        if applied_from:
            apps = [a for a in apps if applied_from <= a["applied_at"] < applied_to]
        apps = {a["id"]: a for a in apps}
        params = {"org": self.org_id, "apps": list(apps)}
        stages = await self._rows(
            """
            SELECT p.application_id, s.stage_type, s.stage_order, s.closed_at AS stage_closed_at,
                   p.unlocked_at, p.started_at, p.completed_at, p.grading_status, p.ai_score,
                   p.human_score, p.pass_mark, p.decision, p.decision_at, p.decision_sent_at,
                   p.grading_meta ->> 'language' AS language
            FROM candidate_pipeline_progress p
            JOIN group_pipeline_stages s ON s.stage_id = p.stage_id
            WHERE s.organization_id = :org AND p.application_id = ANY(:apps)
            """,
            **params,
        )
        related = {
            "flags": "SELECT application_id, severity, status FROM proctoring_flags",
            "offers": "SELECT application_id FROM offers",
            "hires": "SELECT application_id, hired_at FROM hires",
        }
        data = {"positions": positions, "apps": apps, "stages": stages}
        for name, sql in related.items():
            data[name] = await self._rows(f"{sql} WHERE organization_id = :org AND application_id = ANY(:apps)", **params)
        return data

    async def _view(self, view, position_id=None, date_from=None, date_to=None):
        date_to = date_to or self.now.date()
        date_from = date_from or date_to - timedelta(days=89)
        start = datetime.combine(date_from, time.min)
        end = datetime.combine(date_to, time.min) + timedelta(days=1)
        span = {"from": date_from.isoformat(), "to": date_to.isoformat()}

        if view == "admin" and self.role != "admin":
            raise ForbiddenException("Admin access required")
        positions = await self.positions()
        if view == "position":
            positions = [p for p in positions if p["id"] == position_id]
            if not positions:
                raise NotFoundException("Position not found")

        empty = None
        if not positions:
            empty = ("no data yet: there are no positions in your organization" if self.role == "admin"
                     else "no data yet: no positions are assigned to you")

        if view == "today":
            data = await self._load(positions)
            sections, span = today_view(data, self.now), {"as_of": self.now.isoformat() + "Z"}
        elif view == "position":
            data = await self._load(positions, start, end)
            sections = position_view(data)
            if not data["apps"]:
                empty = f"no data yet: no applications between {span['from']} and {span['to']}"
        elif view == "admin":
            data = await self._load(positions)
            data["users"] = await self._rows(
                """
                SELECT user_id AS id, first_name || ' ' || last_name AS name, role
                FROM organization_users
                WHERE organization_id = :org AND NOT is_deleted AND lower(status) = 'active'
                  AND lower(role) IN ('hr', 'technical')
                ORDER BY first_name, last_name
                """,
                org=self.org_id,
            )
            sections = admin_view(data, self.now, start, end)
        else:
            data = await self._load(positions)
            sections = quality_view(data, start, end)

        return data, {
            "view": view,
            "scope": "your organization" if self.role == "admin" else "your positions",
            "range": span,
            "empty_reason": empty,
            "sections": sections,
        }

    async def view(self, view, **filters) -> dict:
        _, result = await self._view(view, **filters)
        for part in result["sections"]:
            for item in part["metrics"] + part.get("extra", []):
                item["people_count"] = len(item.pop("_people"))
        return result

    async def people(self, view, key, **filters) -> dict:
        """The applications behind one number, rebuilt the same way as the number."""
        data, result = await self._view(view, **filters)
        item = next((m for part in result["sections"]
                     for m in part["metrics"] + part.get("extra", []) if m["key"] == key), None)
        if item is None:
            raise NotFoundException("Metric not found")

        changes = {}
        if item["_people"]:
            for row in await self._rows(
                """
                SELECT DISTINCT ON (application_id) application_id, type, actor_type, created_at
                FROM application_events
                WHERE organization_id = :org AND application_id = ANY(:apps)
                ORDER BY application_id, created_at DESC
                """,
                org=self.org_id, apps=list(item["_people"]),
            ):
                changes[row["application_id"]] = {
                    "type": row["type"], "by": row["actor_type"], "at": row["created_at"].isoformat() + "Z",
                }
        titles = {p["id"]: p["title"] for p in data["positions"]}
        people = []
        for app_id, note in item["_people"].items():
            app = data["apps"][app_id]
            people.append({
                "application_id": str(app_id), "candidate_id": str(app["candidate_id"]), "name": app["name"],
                "position": titles[app["position_id"]], "note": note, "last_change": changes.get(app_id),
            })
        people.sort(key=lambda p: p["name"])
        return {"label": item["label"], "definition": item["definition"], "range": result["range"], "people": people}
