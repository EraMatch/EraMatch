from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.api.v1.consent import require_consent
from app.api.v1.router import router
from app.services.consent import delete_file


@pytest.mark.asyncio
async def test_recordings_are_refused_without_consent():
    result = MagicMock()
    result.scalars.return_value.first.return_value = None
    session = MagicMock(execute=AsyncMock(return_value=result))
    with pytest.raises(HTTPException) as error:
        await require_consent(MagicMock(candidate_id=uuid4()), session)
    assert error.value.status_code == 403


@pytest.mark.parametrize("path", ["/assessment/recording", "/interview/response"])
def test_upload_routes_ask_for_consent(path):
    route = next(r for r in router.routes if r.path == path)
    assert require_consent in [d.call for d in route.dependant.dependencies]


def test_only_files_under_static_are_deleted(tmp_path):
    (tmp_path / "static").mkdir()
    (tmp_path / "static" / "a.webm").write_bytes(b"x")
    (tmp_path / "secret").write_bytes(b"x")

    assert delete_file("/static/a.webm", str(tmp_path))
    assert not (tmp_path / "static" / "a.webm").exists()
    assert not delete_file("/static/../secret", str(tmp_path))
    assert not delete_file("https://storage.example/a.webm", str(tmp_path))
    assert (tmp_path / "secret").exists()
