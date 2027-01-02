"""
Every route against every role, and against a second organization.

The routes come from the app. routes.txt says who may call each one, so a new route fails until it is listed.
"""
import re
import uuid
from pathlib import Path

import fastapi.routing
import pytest
from sqlalchemy import text
from world import add_interview, make_org

import app.models as m
from app.api import deps
from app.main import app
from app.services.consent import CONSENT_VERSION

LISTED = Path(__file__).with_name("routes.txt")
SCHEMA = app.openapi()
ROLES = ("admin", "hr", "technical", "candidate")
ALLOWED = {
    "admin": {"admin"},
    "hr": {"hr"},
    "recruiter": {"admin", "hr", "technical"},
    "candidate": {"candidate"},
}
GUARDS = [
    (deps.require_admin, "admin"),
    (deps.require_hr, "hr"),
    (deps.require_technical, "technical"),
    (deps.require_recruiter, "recruiter"),
    (deps.get_current_active_user, "recruiter"),
    (deps.get_current_candidate, "candidate"),
]
# these never end, so they are only checked for the role
STREAMS = ("/stream",)


def calls(dependant):
    for item in dependant.dependencies:
        yield item.call
        yield from calls(item)


def guard(route):
    used = list(calls(route.dependant))
    for function, name in GUARDS:
        if function in used:
            return name
    names = {getattr(f, "__name__", "") for f in used}
    if "verify_service_key" in names or "verify_webhook_secret" in names:
        return "service"
    return "public"


def routes():
    # newer fastapi keeps included routers nested
    flat = getattr(fastapi.routing, "iter_route_contexts", list)
    found = {}
    for route in flat(app.routes):
        if getattr(route, "dependant", None):
            for method in route.methods - {"HEAD", "OPTIONS"}:
                found[f"{method} {route.path}"] = guard(route)
    return found


ROUTES = routes()


def expected():
    rows = [line.split() for line in LISTED.read_text().splitlines() if line.strip()]
    return {f"{method} {path}": who for who, method, path in rows}


def test_every_route_is_listed():
    listed = expected()
    assert sorted(ROUTES.keys() - listed.keys()) == [], "new routes: add them to routes.txt"
    assert sorted(listed.keys() - ROUTES.keys()) == [], "routes that no longer exist"
    assert {r: w for r, w in ROUTES.items() if listed[r] != w} == {}, "the access rule changed"


# ── requests built from the schema ───────────────────────────────────────────


def resolve(schema):
    while "$ref" in schema:
        schema = SCHEMA["components"]["schemas"][schema["$ref"].rsplit("/", 1)[1]]
    if "allOf" in schema:
        return resolve(schema["allOf"][0])
    if "anyOf" in schema:
        return resolve(next(s for s in schema["anyOf"] if s.get("type") != "null"))
    return schema


def value(schema, name, ids, depth=0):
    schema = resolve(schema)
    kind, form = schema.get("type"), schema.get("format", "")
    if "enum" in schema or "const" in schema:
        return schema.get("const") or schema["enum"][0]
    if form == "uuid" or name.endswith("_id"):
        return ids.get(name) or str(uuid.uuid4())
    if kind == "array":
        return [value(schema.get("items", {"type": "string"}), re.sub("s$", "", name), ids, depth + 1)] if depth < 5 else []
    if kind == "object" or "properties" in schema:
        required = schema.get("required", [])
        return {
            k: value(v, k, ids, depth + 1)
            for k, v in schema.get("properties", {}).items()
            if k in required or k.endswith(("_id", "_ids"))
        }
    if kind in ("integer", "number"):
        return max(1, schema.get("minimum", 1))
    if kind == "boolean":
        return True
    if "date" in form:
        return "2030-01-01T10:00:00Z"
    if form == "email":
        return "probe@example.com"
    return ids.get(name) or "x" * max(8, schema.get("minLength", 0))


def call(client, route, headers, ids, sent_ids=None):
    """ids go in the path, sent_ids in the query and the body."""
    path_ids, ids = ids, sent_ids or ids
    method, path = route.split()
    operation = SCHEMA["paths"][path][method.lower()]
    url = re.sub(r"\{(\w+)\}", lambda match: str(path_ids.get(match[1]) or uuid.uuid4()), path)
    params = {
        p["name"]: value(p["schema"], p["name"], ids)
        for p in operation.get("parameters", [])
        if p["in"] == "query" and (p.get("required") or p["name"].endswith("_id"))
    }
    sent = {}
    for kind, body in operation.get("requestBody", {}).get("content", {}).items():
        if kind == "application/json":
            sent["json"] = value(body["schema"], "body", ids)
            continue
        sent = {"data": {}, "files": {}}
        schema = resolve(body["schema"])
        for name, field in schema["properties"].items():
            inner = resolve(field)
            inner = resolve(inner.get("items", inner))
            if inner.get("format") == "binary" or "contentMediaType" in inner:
                sent["files"][name] = ("cv.pdf", b"%PDF-1.4 probe", "application/pdf")
            elif name in schema.get("required", []):
                sent["data"][name] = str(value(field, name, ids))
    return client.request(method, url, headers=headers, params=params, **sent)


@pytest.fixture(autouse=True)
def nothing_leaves(monkeypatch, tmp_path):
    """No queue, no email, no AI service, and uploads go to a temporary folder."""
    from celery.app.task import Task

    from app.core.config import settings
    from app.services.email import EmailService

    async def sent(*args, **kwargs):
        return "sent"

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(settings, "DEBUG", True)
    monkeypatch.setattr(settings, "AI_SERVICE_KEY", uuid.uuid4().hex * 2)
    monkeypatch.setattr(settings, "WEBHOOK_SECRET", uuid.uuid4().hex)
    monkeypatch.setattr(settings, "AI_SERVICE_URL", "http://127.0.0.1:9")
    monkeypatch.setattr(Task, "apply_async", lambda *args, **kwargs: None)
    for name in [n for n in vars(EmailService) if n.startswith("send")]:
        monkeypatch.setattr(EmailService, name, staticmethod(sent))


def add_everything(db, world):
    """One row of each kind a route can name by id."""
    org, tag = world.org.id, world.tag

    def add(row):
        db.add(row)
        db.commit()
        return row

    group = add(m.CandidateGroup(position_id=world.position.id, organization_id=org, group_name=f"group {tag}"))
    assessment = add(m.Assessment(organization_id=org, title=f"assessment {tag}"))
    first = None
    for order, kind in enumerate(("assessment", "ai_interview", "live_interview"), start=1):
        stage = add(m.GroupStageConfig(
            group_id=group.id, organization_id=org, stage_type=kind, stage_order=order, state="active",
            config_id=assessment.id if kind == "assessment" else None,
        ))
        add(m.CandidateStageProgress(application_id=world.application.id, stage_id=stage.stage_id, status="unlocked"))
        first = stage.stage_id if order == 1 else first
    world.position.job_title = f"engineer {tag}"
    world.application.group_id = group.id
    add(world.application)
    question = add(m.QuestionBank(
        organization_id=org, question_text=f"question {tag}", question_type="essay", question_config={},
    ))
    rubric = add(m.LiV2Rubric(organization_id=org, group_id=group.id, dimensions=[{"name": tag}]))
    offer = add(m.Offer(
        organization_id=org, application_id=world.application.id, position_id=world.position.id,
    ))
    request = add(m.ApprovalRequest(
        organization_id=org, requester_id=world.users["hr"].id, request_type="position",
        data={"note": tag},
    ))
    job = add(m.QuestionImportJob(
        organization_id=org, created_by_user_id=world.users["hr"].id, status="pending",
        import_type="Generative", source_filename=tag, draft_questions=[],
    ))
    add(m.UserPermission(user_id=world.users["hr"].id))
    add(m.ConsentRecord(candidate_id=world.candidate.id, organization_id=org, version=CONSENT_VERSION))
    interview, response = add_interview(db, world)
    return {
        "group_id": group.id, "position_id": world.position.id, "candidate_id": world.candidate.id,
        "application_id": world.application.id, "project_id": world.project.id, "assessment_id": assessment.id,
        "question_id": question.id, "rubric_id": rubric.id, "offer_id": offer.id, "request_id": request.id,
        "job_id": job.id, "task_id": job.id, "user_id": world.users["hr"].id, "session_id": interview.session_id,
        "interview_id": interview.session_id, "response_id": response.response_id, "stage_type": "assessment",
        "stage": "assessment", "view": "today", "stage_id": first,
    }


# ── roles ────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("caller", ["nobody", *ROLES])
def test_only_the_listed_roles_get_in(client, two_orgs, caller):
    headers = two_orgs[0].headers.get(caller, {"Authorization": "Bearer not-a-token"})
    wrong = {}
    for route, who in ROUTES.items():
        if who == "public" or caller in ALLOWED.get(who, ()):
            continue
        status = call(client, route, headers, {}).status_code
        # a service route can also be switched off on this server
        if status not in ((401, 403, 404, 422, 503) if who == "service" else (401, 403)):
            wrong[route] = status
    assert wrong == {}


# ── a second organization ────────────────────────────────────────────────────


def rows(db, tables):
    return {
        (table, line)
        for table in tables
        for (line,) in db.execute(text(f'select to_jsonb(t)::text from "{table}" t'))
    }


@pytest.mark.parametrize("path", ["our ids in the path", "their ids in the path"])
def test_another_organization_sees_and_changes_nothing(client, db, two_orgs, path):
    ours, theirs = two_orgs
    ids = {k: str(v) for k, v in add_everything(db, ours).items()}
    tables = [name for (name,) in db.execute(text("select tablename from pg_tables where schemaname = 'public'"))]
    mine = {row for row in rows(db, tables) if str(theirs.org.id) not in row[1]}
    path_ids = ids
    if path.startswith("their"):
        path_ids = {k: str(v) for k, v in add_everything(db, theirs).items()}
    own_ids = {v for v in ids.values() if len(v) == 36} | {str(ours.org.id)}
    known = rows(db, tables)
    seen, touched = {}, {}

    order = ["GET", "POST", "PUT", "PATCH", "DELETE"]
    for route in sorted(ROUTES, key=lambda r: (order.index(r.split()[0]), r)):
        who = ROUTES[route]
        if who in ("public", "service") or route.endswith(STREAMS) or "logout" in route:
            continue
        for role in ALLOWED[who]:
            response = call(client, route, theirs.headers[role], path_ids, ids)
            request = response.request
            sent = f"{request.url} {request.content!r}"
            if ours.tag in response.text or any(i in response.text and i not in sent for i in own_ids):
                seen[route] = response.status_code
            if route.startswith("GET") or response.status_code >= 300:
                continue
            db.rollback()
            now = rows(db, tables)
            lost = mine - now
            linked = {row for row in now - known if any(i in row[1] for i in own_ids)}
            if lost or linked:
                touched[route] = sorted({table for table, _ in lost | linked})
                mine &= now
            known |= now
    assert {"shown": seen, "changed or linked": touched} == {"shown": {}, "changed or linked": {}}


def test_an_answer_to_a_question_of_another_organization_is_refused(client, db, two_orgs):
    ours, theirs = two_orgs
    question = add_everything(db, ours)["question_id"]
    own = add_everything(db, theirs)
    attempt = m.OngoingAssessment(
        assessment_id=own["assessment_id"], application_id=theirs.application.id, organization_id=theirs.org.id,
        assigned_questions={}, status="in_progress",
    )
    db.add(attempt)
    db.commit()
    answer = {"session_id": str(attempt.id), "question_order": 1, "answer_data": {"text": "x"}}
    for asked, status in ((question, 404), (own["question_id"], 200)):
        sent = client.post(
            "/api/v1/assessment/answer", headers=theirs.headers["candidate"], json={**answer, "question_id": str(asked)}
        )
        assert sent.status_code == status, sent.text


def test_a_test_of_another_organization_can_not_be_started(client, db, two_orgs):
    ours, theirs = two_orgs
    foreign, own = add_everything(db, ours), add_everything(db, theirs)
    for test, status in ((foreign, 404), (own, 200)):
        sent = client.post(
            "/api/v1/assessment/start", headers=theirs.headers["candidate"],
            json={"stage_id": str(own["stage_id"]), "assessment_id": str(test["assessment_id"])},
        )
        assert sent.status_code == status, sent.text


def test_a_failed_registration_does_not_show_the_database_error(client, two_orgs):
    ours, theirs = two_orgs
    body = {"firstName": "a", "lastName": "b", "email": ours.users["hr"].email, "role": "hr"}
    sent = client.post("/api/v1/admin/members/register", headers=theirs.headers["admin"], json=body)
    assert sent.status_code >= 400
    assert "INSERT" not in sent.text and "$2b$" not in sent.text
