"""
EraMatch MCP server (streamable HTTP).

Read tools, and two write tools that only prepare something the person has to
confirm in the portal. Every output field is picked by name.
"""
import os
from typing import Literal
from uuid import UUID

from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp_types import ToolAnnotations

from .backend import Backend, portal_url
from .safety import NOTICE, clean, clean_list, link

mcp = MCPServer(
    "eramatch",
    instructions=(
        "EraMatch recruiting data, limited to what the signed in person may see. " + NOTICE +
        " AI scores are suggestions and people decide. A missing score means not graded, never zero. "
        "Nothing is applied until the person confirms it in the portal."
    ),
)

READ = ToolAnnotations(read_only_hint=True)
WRITE = ToolAnnotations(read_only_hint=False, destructive_hint=False)
PAGE_SIZE = 20
Stage = Literal["assessment", "ai_interview", "live_interview"]


async def _session(ctx: Context, tool: str) -> Backend:
    """one activity row per tool call, written before anything else runs"""
    backend = Backend(ctx)
    try:
        await backend.post("/recruiter/mcp/activity", {"tool": tool})
    except ToolError:
        await backend.__aexit__()
        raise
    return backend


def _page(items: list, page: int) -> tuple[list, bool]:
    start = (max(page, 1) - 1) * PAGE_SIZE
    return items[start:start + PAGE_SIZE], len(items) > start + PAGE_SIZE


def _result_item(item: dict) -> dict:
    evidence = link(item.get("evidence_url"))
    if evidence and evidence.startswith("/"):
        evidence = portal_url(evidence)
    return {
        "application_id": item.get("application_id"),
        "candidate_id": item.get("candidate_id"),
        "candidate_provided": {"name": clean(item.get("name"))},
        "grading_status": item.get("grading_status"),
        "score": item.get("effective_score"),
        "score_from": None if item.get("effective_score") is None
        else "person" if item.get("human_score") is not None else "ai",
        "verdict": item.get("verdict"),
        "decision": item.get("decision"),
        "sent_to_candidate": item.get("sent_at") is not None,
        "evidence_url": evidence,
    }


async def _results(backend: Backend, group_id, stage: str) -> dict:
    return await backend.get(f"/recruiter/groups/{group_id}/results", stage=stage)


@mcp.tool(annotations=READ)
async def list_positions(ctx: Context, status: str | None = None, page: int = 1) -> dict:
    """Positions you can see, with their candidate groups and pipeline stages."""
    async with await _session(ctx, "list_positions") as backend:
        rows = await backend.get(
            "/recruiter/mcp/positions", status=status, skip=(max(page, 1) - 1) * PAGE_SIZE, limit=PAGE_SIZE
        )
    return {"positions": rows, "page": page, "has_more": len(rows) == PAGE_SIZE}


@mcp.tool(annotations=READ)
async def find_candidates(ctx: Context, query: str = "", position: str = "", page: int = 1) -> dict:
    """Find candidates by part of a name or a skill, optionally within a position title."""
    async with await _session(ctx, "find_candidates") as backend:
        rows = await backend.get("/recruiter/candidates")
    wanted, role = query.strip().lower(), position.strip().lower()
    matches = [
        r for r in rows
        if (not wanted or wanted in str(r.get("name", "")).lower()
            or any(wanted in str(s).lower() for s in r.get("skills") or []))
        and (not role or role in str(r.get("position") or "").lower())
    ]
    items, has_more = _page(matches, page)
    return {
        "notice": NOTICE,
        "candidates": [
            {
                "candidate_id": r.get("id"),
                "application_id": r.get("applicationId"),
                "group_id": r.get("groupId"),
                "position": clean(r.get("position")),
                "candidate_provided": {"name": clean(r.get("name")), "skills": clean_list(r.get("skills"), 8)},
            }
            for r in items
        ],
        "total": len(matches),
        "page": page,
        "has_more": has_more,
    }


@mcp.tool(annotations=READ)
async def candidate_summary(ctx: Context, candidate_id: UUID) -> dict:
    """One candidate: applications, stage results and links to the evidence in the portal."""
    async with await _session(ctx, "candidate_summary") as backend:
        data = await backend.get(f"/recruiter/mcp/candidates/{candidate_id}")
        applications = []
        for a in data["applications"]:
            stages = []
            for s in a["stages"]:
                entry = {"stage": s["stage"], "progress": s["status"]}
                if a["group_id"]:
                    try:
                        results = await _results(backend, a["group_id"], s["stage"])
                    except ToolError as error:
                        entry["result_unavailable"] = str(error)
                    else:
                        mine = [i for i in results["items"] if i["application_id"] == a["application_id"]]
                        if mine:
                            result = _result_item(mine[0])
                            del result["candidate_provided"], result["candidate_id"], result["application_id"]
                            entry.update(result, pass_mark=results.get("pass_mark"))
                stages.append(entry)
            applications.append({
                "application_id": a["application_id"],
                "group_id": a["group_id"],
                "position": clean(a["position"]),
                "status": a["status"],
                "cv_match_score": a["cv_match_score"],
                "candidate_provided": {
                    "skills": clean_list(a["skills"]),
                    "experience_years": a["experience_years"],
                },
                "stages": stages,
            })
    github = data.get("github")
    return {
        "notice": NOTICE,
        "candidate_id": data["candidate_id"],
        "candidate_provided": {"name": clean(data["name"]), "github_url": link(data.get("github_url"))},
        "applications": applications,
        "github": github and {
            "ai_score": github.get("ai_score"),
            "analyzed_at": github.get("analyzed_at"),
            "candidate_provided": {
                "username": clean(github.get("username"), 60),
                "languages": clean_list(github.get("languages"), 8),
            },
        },
        "profile_url": portal_url(f"/recruiter/candidates/{candidate_id}"),
    }


@mcp.tool(annotations=READ)
async def group_results(ctx: Context, group_id: UUID, stage: Stage, page: int = 1) -> dict:
    """Results of one stage for a group: scores, verdicts and decisions."""
    async with await _session(ctx, "group_results") as backend:
        data = await _results(backend, group_id, stage)
    items, has_more = _page(data["items"], page)
    return {
        "notice": NOTICE,
        "stage": data.get("stage"),
        "pass_mark": data.get("pass_mark"),
        "counts": data.get("counts"),
        "items": [_result_item(i) for i in items],
        "page": page,
        "has_more": has_more,
        "group_url": portal_url(f"/recruiter/group/{group_id}"),
    }


@mcp.tool(annotations=READ)
async def needs_attention(ctx: Context, page: int = 1) -> dict:
    """What is waiting on you: your groups with results to review, and actions to confirm."""
    size = 5
    async with await _session(ctx, "needs_attention") as backend:
        data = await backend.get("/recruiter/mcp/attention", skip=(max(page, 1) - 1) * size, limit=size)
        groups = []
        for g in data["groups"]:
            stages = []
            for s in g["stages"]:
                try:
                    counts = (await _results(backend, g["group_id"], s["stage"]))["counts"]
                    stages.append({"stage": s["stage"], "state": s["state"], **counts})
                except ToolError as error:
                    stages.append({"stage": s["stage"], "state": s["state"], "unavailable": str(error)})
            groups.append({
                "group_id": g["group_id"],
                "name": clean(g["name"]),
                "position": clean(g["position"]),
                "stages": stages,
                "group_url": portal_url(f"/recruiter/group/{g['group_id']}"),
            })
    return {
        "groups": groups,
        "actions_waiting_for_confirmation": data["actions_waiting_for_confirmation"],
        "page": page,
        "has_more": data["has_more"],
    }


@mcp.tool(annotations=READ)
async def funnel(ctx: Context, group_id: UUID) -> dict:
    """Counts per stage for one group."""
    async with await _session(ctx, "funnel") as backend:
        group = await backend.get(f"/recruiter/mcp/groups/{group_id}")
        stages = []
        for s in group["stages"]:
            try:
                data = await _results(backend, group_id, s["stage"])
            except ToolError as error:
                stages.append({"stage": s["stage"], "unavailable": str(error)})
                continue
            decisions = [i.get("decision") for i in data["items"]]
            stages.append({
                "stage": s["stage"],
                "state": s["state"],
                "people": len(decisions),
                **data["counts"],
                "advanced": decisions.count("advanced"),
                "held": decisions.count("held"),
                "rejected": decisions.count("rejected"),
            })
    return {"group_id": str(group_id), "name": clean(group["name"]),
            "applications": group["applications"], "stages": stages}


def _prepared(action: dict) -> dict:
    return {
        "action_id": action["id"],
        "status": "waiting for your confirmation, nothing has changed yet",
        "confirm_url": portal_url("/recruiter/settings?tab=assistants"),
    }


@mcp.tool(annotations=WRITE)
async def draft_note(ctx: Context, application_id: UUID, content: str) -> dict:
    """Draft a note on an application. It is saved only after you confirm it in the portal."""
    async with await _session(ctx, "draft_note") as backend:
        action = await backend.post(
            "/recruiter/mcp/pending-actions",
            {"kind": "note", "application_id": str(application_id), "content": content},
        )
    return _prepared(action)


@mcp.tool(annotations=WRITE)
async def prepare_decision(
    ctx: Context,
    group_id: UUID,
    stage: Stage,
    application_ids: list[UUID],
    decision: Literal["advanced", "held", "rejected"],
    reason: str | None = None,
) -> dict:
    """Prepare a stage decision for you to confirm in the portal. This does not apply it."""
    async with await _session(ctx, "prepare_decision") as backend:
        action = await backend.post(
            "/recruiter/mcp/pending-actions",
            {
                "kind": "decision",
                "group_id": str(group_id),
                "stage": stage,
                "application_ids": [str(i) for i in application_ids],
                "decision": decision,
                "reason": reason,
            },
        )
    return _prepared(action)


def settings() -> dict:
    """keyword arguments for the http app; set MCP_ALLOWED_HOSTS when not on localhost"""
    hosts = [h.strip() for h in os.getenv("MCP_ALLOWED_HOSTS", "").split(",") if h.strip()]
    options = {"stateless_http": True, "json_response": True, "host": os.getenv("MCP_HOST", "127.0.0.1")}
    if hosts:
        options["transport_security"] = TransportSecuritySettings(
            allowed_hosts=hosts, allowed_origins=[f"https://{h}" for h in hosts]
        )
    return options


def main() -> None:
    mcp.run(transport="streamable-http", port=int(os.getenv("MCP_PORT", "8765")), **settings())


if __name__ == "__main__":
    main()
