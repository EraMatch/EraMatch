"""calls the eramatch api with the caller's own token. no database access here."""
import os

import httpx
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError

# tests replace this with a stubbed backend
transport: httpx.AsyncBaseTransport | None = None


def portal_url(path: str) -> str:
    return os.getenv("PORTAL_URL", "http://localhost:5173").rstrip("/") + path


class Backend:
    def __init__(self, ctx: Context):
        authorization = (ctx.headers or {}).get("authorization", "")
        if not authorization.startswith("Bearer emt_"):
            raise ToolError("Send an EraMatch access token: Authorization: Bearer emt_...")
        self.client = httpx.AsyncClient(
            base_url=os.getenv("BACKEND_URL", "http://localhost:8000/api/v1").rstrip("/"),
            headers={"Authorization": authorization},
            timeout=30,
            transport=transport,
        )

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        await self.client.aclose()

    async def request(self, method: str, path: str, **kwargs):
        try:
            response = await self.client.request(method, path, **kwargs)
        except httpx.HTTPError:
            raise ToolError("EraMatch is not reachable") from None
        if response.is_error:
            raise ToolError(f"EraMatch refused ({response.status_code}): {_detail(response)}")
        return response.json() if response.content else None

    async def get(self, path: str, **params):
        return await self.request("GET", path, params={k: v for k, v in params.items() if v is not None})

    async def post(self, path: str, body: dict):
        return await self.request("POST", path, json=body)


def _detail(response: httpx.Response) -> str:
    try:
        detail = response.json().get("detail")
    except (ValueError, AttributeError):
        return "no details"
    if isinstance(detail, dict):
        detail = detail.get("message")
    return detail[:300] if isinstance(detail, str) else "invalid request"
