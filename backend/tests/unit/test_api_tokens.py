"""Which routes a personal access token may call, and when it stops working."""

from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from app.core.exceptions import ForbiddenException, UnauthorizedException
from app.services import api_tokens

ID = "7b0d8f0a-1111-4222-8333-944445555666"


@pytest.mark.parametrize("method, path, scope", [
    ("GET", "/api/v1/recruiter/candidates", "read"),
    ("GET", f"/api/v1/recruiter/groups/{ID}/results", "read"),
    ("POST", "/api/v1/recruiter/mcp/pending-actions", "decide"),
])
def test_listed_routes(method, path, scope):
    assert api_tokens.required_scope(method, path) == scope


@pytest.mark.parametrize("method, path", [
    ("POST", f"/api/v1/recruiter/groups/{ID}/results/decisions"),
    ("POST", f"/api/v1/recruiter/groups/{ID}/results/send"),
    ("POST", f"/api/v1/recruiter/mcp/pending-actions/{ID}/confirm"),
    ("GET", "/api/v1/recruiter/mcp/tokens"),
    ("POST", "/api/v1/recruiter/mcp/tokens"),
    ("POST", "/api/v1/recruiter/candidate_note"),
    ("GET", "/api/v1/recruiter/candidates/extra"),
    ("GET", "/api/v1/candidate/details"),
])
def test_everything_else_is_closed(method, path):
    assert api_tokens.required_scope(method, path) is None


def _call(row, method="GET", path="/api/v1/recruiter/candidates"):
    result = MagicMock()
    result.scalars.return_value.first.return_value = row
    session = MagicMock()
    session.execute = AsyncMock(return_value=result)
    request = SimpleNamespace(method=method, url=SimpleNamespace(path=path), state=SimpleNamespace())
    return api_tokens.authenticate(session, "emt_x", request)


def _row(**changes):
    values = dict(revoked_at=None, expires_at=datetime.utcnow() + timedelta(days=1), scope="read")
    return SimpleNamespace(**{**values, **changes})


@pytest.mark.asyncio
@pytest.mark.parametrize("row", [
    None,
    _row(expires_at=datetime.utcnow() - timedelta(seconds=1)),
    _row(revoked_at=datetime.utcnow()),
])
async def test_unknown_expired_and_revoked_are_rejected(row):
    with pytest.raises(UnauthorizedException):
        await _call(row)


@pytest.mark.asyncio
async def test_read_token_cannot_write():
    with pytest.raises(ForbiddenException):
        await _call(_row(), "POST", "/api/v1/recruiter/mcp/pending-actions")
