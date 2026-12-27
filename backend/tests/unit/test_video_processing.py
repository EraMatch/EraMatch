"""a failed transcription leaves no transcript and no score."""
import httpx
import pytest

from worker.tasks import video


@pytest.mark.parametrize(
    "reply",
    [httpx.Response(503, json={}), httpx.Response(200, json={"transcript": "  "})],
)
def test_transcription_failure_is_marked_failed(monkeypatch, reply):
    failed, statuses = [], []
    real = httpx.Client
    monkeypatch.setattr(video.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(lambda r: reply)))
    monkeypatch.setattr(video, "_is_cancelled", lambda response_id: False)
    monkeypatch.setattr(video, "_set_processing_status", lambda *args: statuses.append(args))
    monkeypatch.setattr(video, "_save_failure", lambda response_id, reason: failed.append(reason))
    monkeypatch.setattr(video, "finish_response", lambda response_id: None)
    monkeypatch.setattr(video, "log_debug", lambda *args: None)
    monkeypatch.setattr(video, "ai_service_headers", lambda *a: {})
    monkeypatch.setattr(video, "_get_db_conn", lambda: type("C", (), {"cursor": lambda s: None, "close": lambda s: None})())
    monkeypatch.setattr(video.interview_grading, "organization_of", lambda cursor, response_id: None)
    monkeypatch.setattr(video.interview_grading, "grade_transcript", lambda *args: pytest.fail("graded"))

    with pytest.raises(video.GradingFailed):
        video.process_video_logic("r1", "http://x/video.webm", "question")
    assert len(failed) == 1
