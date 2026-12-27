"""Every group action must load the group through the caller's organization first.

The methods are discovered by signature, so a new group action without the
check fails here without anyone having to remember to add a test.
"""

import inspect
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from app.core.exceptions import NotFoundException
from app.services.group import GroupService
from app.services.recruiter import RecruiterService


def _methods(service, owner):
    return [
        pytest.param(service, name, id=f"{service.__name__}.{name}")
        for name, method in inspect.getmembers(service, inspect.iscoroutinefunction)
        if not name.startswith("_")
        # an optional id is only a list filter, those queries filter by organization
        and (p := inspect.signature(method).parameters.get(owner)) is not None
        and p.default is inspect.Parameter.empty
    ]


def _session_without_a_match():
    """A session where no group belongs to the caller's organization."""
    result = MagicMock()
    result.scalars.return_value.first.return_value = None
    result.scalars.return_value.all.return_value = []
    result.scalar_one_or_none.return_value = None
    result.all.return_value = []
    session = MagicMock()
    session.execute = AsyncMock(return_value=result)
    session.get = AsyncMock(return_value=None)
    session.commit = AsyncMock()
    session.flush = AsyncMock()
    session.delete = AsyncMock()
    return session


def _arguments(method):
    known = {"application_ids": [uuid4()], "action": "reject", "actions": [], "stage": "assessment"}
    return {
        name: known.get(name, uuid4() if name.endswith("_id") else MagicMock())
        for name, p in inspect.signature(method).parameters.items()
        if name != "self" and (p.default is inspect.Parameter.empty or name in known)
    }


GROUP_METHODS = _methods(GroupService, "group_id") + _methods(RecruiterService, "group_id")
POSITION_METHODS = _methods(RecruiterService, "position_id") + _methods(RecruiterService, "project_id")


def test_group_methods_are_discovered():
    names = {p.id for p in GROUP_METHODS}
    assert {"GroupService.bulk_progress", "RecruiterService.get_group_analysis"} <= names


@pytest.mark.asyncio
@pytest.mark.parametrize("service, name", GROUP_METHODS + POSITION_METHODS)
async def test_record_from_another_organization_is_not_found(service, name):
    session = _session_without_a_match()
    user = SimpleNamespace(id=uuid4(), organization_id=uuid4(), role="hr")
    method = getattr(service(session, user), name)

    with pytest.raises(NotFoundException):
        await method(**_arguments(method))

    session.add.assert_not_called()
    session.delete.assert_not_called()
    session.commit.assert_not_called()


@pytest.mark.asyncio
async def test_an_empty_selection_does_not_skip_the_check():
    service = GroupService(_session_without_a_match(), SimpleNamespace(id=uuid4(), organization_id=uuid4()))
    with pytest.raises(NotFoundException):
        await service.bulk_progress(uuid4(), [], "reject")
    with pytest.raises(NotFoundException):
        await service.send_offers(uuid4(), [], "subject", "body")
