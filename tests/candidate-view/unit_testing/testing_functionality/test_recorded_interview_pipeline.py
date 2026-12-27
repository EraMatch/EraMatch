"""
Recorded interview pipeline: transcribe, grade against the approved checks, save.

Runs worker/tasks/video.py with the network, the database and the graders faked.
"""
import json
import os
import sys
from unittest.mock import MagicMock

import pytest

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://test:test@localhost:5432/test")
os.environ.setdefault("AI_SERVICE_URL", "http://localhost:8001")
os.environ.setdefault("AI_SERVICE_KEY", "test-only-key-" + "x" * 32)
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../../../../backend"))

from app.services.grading.engine import GradeResult  # noqa: E402
from worker.tasks import video  # noqa: E402


@pytest.fixture
def pipeline(monkeypatch):
    """call it to process one answer, then look at what was sent, graded and saved."""
    seen = MagicMock(posts=[], graded=[], statuses=[])
    cursor = seen.cursor
    cursor.rowcount = 1
    cursor.fetchone.return_value = ("session", 1, None)
    client = MagicMock()
    client.__enter__.return_value.post.side_effect = lambda url, **kw: (
        seen.posts.append((url, kw["json"]))
        or MagicMock(
            status_code=200 if "/transcribe/" in url else 503,
            json=lambda: {"transcript": "REST is stateless.", "confidence": 0.92},
        )
    )
    monkeypatch.setattr(video.httpx, "Client", lambda **kw: client)
    monkeypatch.setattr(video, "_get_db_conn", lambda: MagicMock(cursor=lambda: cursor))
    monkeypatch.setattr(video, "_set_processing_status", lambda _, status: seen.statuses.append(status))
    monkeypatch.setattr(video, "log_debug", lambda *args: None)
    monkeypatch.setattr(video, "finish_response", lambda response_id: None, raising=False)
    monkeypatch.setattr(video.interview_grading, "organization_of", lambda *args: "org")
    monkeypatch.setattr(video.interview_grading, "report_session", lambda *args: None, raising=False)

    def process(grade=GradeResult("graded", score=82.0), cancelled=()):
        answers = iter(cancelled)
        monkeypatch.setattr(video, "_is_cancelled", lambda _: next(answers, False))
        monkeypatch.setattr(
            video.interview_grading, "grade_transcript", lambda _, *args: seen.graded.append(args) or grade
        )
        seen.result = video.process_video_logic("answer", "http://cdn/a.webm?sig=abc", "Explain REST.")
        return seen

    return process


def saved(seen):
    """values of the update that stores the answer"""
    calls = [c.args for c in seen.cursor.execute.call_args_list if "SET transcript" in c.args[0]]
    assert len(calls) == 1
    names = ("transcript", "confidence", "score", "feedback", "behavior", "status", "id")
    return dict(zip(names, calls[0][1]))


def test_the_recording_is_transcribed_then_graded(pipeline):
    seen = pipeline()
    url, payload = seen.posts[0]
    assert url.endswith("/transcribe/") and payload == {"audio_url": "http://cdn/a.webm?sig=abc"}
    assert seen.graded == [("answer", "Explain REST.", "REST is stateless.", 0.92)]
    assert seen.statuses == ["processing"]


def test_the_score_and_transcript_are_saved(pipeline):
    seen = pipeline()
    row = saved(seen)
    assert (row["transcript"], row["score"], row["status"]) == ("REST is stateless.", 82.0, "completed")
    assert seen.result["evaluation"]["score"] == 82.0


@pytest.mark.parametrize("status", ["needs_review", "grading_failed"])
def test_an_answer_that_could_not_be_graded_has_no_score(pipeline, status):
    seen = pipeline(GradeResult(status, error="graders disagree"))
    row = saved(seen)
    assert row["score"] is None and row["transcript"]
    assert status in json.dumps(json.loads(row["feedback"]))


def test_the_signature_of_the_link_is_not_returned(pipeline):
    assert "sig=" not in json.dumps(pipeline().result, default=str)


def test_a_failed_behavior_analysis_does_not_touch_the_score(pipeline):
    row = saved(pipeline())
    assert row["behavior"] is None and row["score"] == 82.0


@pytest.mark.parametrize(
    "cancelled, posts, graded",
    [((True,), 0, 0), ((False, False, True), 1, 0), ((False, False, False, True), 2, 1)],
)
def test_cancelling_stops_the_work_and_saves_nothing(pipeline, cancelled, posts, graded):
    seen = pipeline(cancelled=cancelled)
    assert seen.result == {"status": "cancelled", "response_id": "answer"}
    assert (len(seen.posts), len(seen.graded)) == (posts, graded)
    assert not any("SET transcript" in c.args[0] for c in seen.cursor.execute.call_args_list)
