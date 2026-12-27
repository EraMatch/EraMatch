"""an upload for an answered question replaces it instead of adding a second row"""

from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from app.api.v1.candidate_interview import submit_video_response


@pytest.mark.asyncio
async def test_retried_upload_updates_the_same_response(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    previous = uuid4()
    owned = MagicMock()
    owned.mappings.return_value.first.return_value = {"status": "in_progress", "questions": {}}
    found = MagicMock()
    found.scalar_one_or_none.return_value = previous
    session = MagicMock()
    session.execute = AsyncMock(side_effect=[owned, found, MagicMock()])
    session.commit = AsyncMock()
    video = MagicMock(filename="response.webm")
    video.file.read = MagicMock(side_effect=[b"x", b""])

    result = await submit_video_response(
        background_tasks=MagicMock(), session=session, candidate=MagicMock(candidate_id=uuid4()),
        session_id=uuid4(), question_id="q1", question_text="why", video=video, reference_answer=None,
    )

    assert result.response_id == str(previous)
    statements = [str(call.args[0]) for call in session.execute.await_args_list]
    assert "UPDATE interview_responses" in statements[-1]
    assert not any("INSERT" in s for s in statements)
