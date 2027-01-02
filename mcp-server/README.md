# EraMatch MCP server

Lets an AI assistant work with EraMatch as you. It only calls the backend API with your access
token, so your role and organization decide what it can see. It has no database access.

## Run

```
pip install -r requirements.txt
BACKEND_URL=http://localhost:8000/api/v1 PORTAL_URL=http://localhost:5173 python -m eramatch_mcp.server
```

The endpoint is `http://127.0.0.1:8765/mcp` (streamable HTTP).

| variable | default | |
|---|---|---|
| `BACKEND_URL` | `http://localhost:8000/api/v1` | EraMatch API |
| `PORTAL_URL` | `http://localhost:5173` | recruiter portal, for links |
| `MCP_HOST`, `MCP_PORT` | `127.0.0.1`, `8765` | where to listen |
| `MCP_ALLOWED_HOSTS` | | comma separated host names, needed when served on a domain |

Serve it over HTTPS only when it is not on your own machine, because the token travels in a header.

## Connect Claude

1. In the recruiter portal open Settings, Assistant access, and create a token. Pick `read`, or
   `decide` if the assistant may draft notes and prepare decisions. The token is shown once.
2. Claude Code:

```
claude mcp add --transport http eramatch http://127.0.0.1:8765/mcp --header "Authorization: Bearer emt_..."
```

3. Claude Desktop (through the `mcp-remote` bridge), in `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "eramatch": {
      "command": "npx",
      "args": ["-y", "mcp-remote", "http://127.0.0.1:8765/mcp", "--header", "Authorization:${AUTH}"],
      "env": { "AUTH": "Bearer emt_..." }
    }
  }
}
```

Connectors added on claude.ai sign in with OAuth, which this server does not offer yet.

## Tools

| tool | scope | |
|---|---|---|
| `list_positions` | read | positions with groups and stages |
| `find_candidates` | read | by name or skill, optionally within a position |
| `candidate_summary` | read | applications, stage results, evidence links |
| `group_results` | read | one stage of a group |
| `needs_attention` | read | your groups waiting for review, actions to confirm |
| `funnel` | read | counts per stage of a group |
| `draft_note` | decide | saved only after you confirm it |
| `prepare_decision` | decide | creates a pending action, applied only when you confirm it |

## Safety

- A token works only on the few routes in `backend/app/services/api_tokens.py`. It cannot confirm
  actions, apply decisions, send outcomes or manage tokens.
- Candidate text is cleaned, trimmed and returned under `candidate_provided`. Answers, reference
  answers, tests, file links and contact details are not returned.
- Each tool call writes a row to `mcp_activity_log`.

## Tests

```
pip install -r requirements-dev.txt
python -m pytest
```

Token and pending action tests are in the backend: `tests/unit/test_api_tokens.py` and
`tests/integration/test_mcp_api.py` (the second needs `MIGRATION_TEST_SERVER`).
