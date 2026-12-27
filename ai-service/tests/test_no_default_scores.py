"""a model that is down or talks nonsense must not turn into a number."""
import os
import sys

from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from routers import evaluate, llm  # noqa: E402
from services import llm_client  # noqa: E402

app = FastAPI()
app.include_router(llm.router, prefix="/llm")
app.include_router(evaluate.router, prefix="/evaluate")
client = TestClient(app)


def test_scoring_routes_that_guessed_are_gone():
    paths = set(app.openapi()["paths"])
    for path in ("/llm/evaluate", "/evaluate/", "/evaluate/grade-essay", "/evaluate/grade-essay-v2",
                 "/evaluate/score-hierarchical", "/evaluate/grade-code"):
        assert path not in paths


def test_complete_maps_failures(monkeypatch):
    body = {"task": "grading_a", "messages": [{"role": "user", "content": "x"}]}
    for error, status in ((llm_client.LLMUnavailable, 503), (llm_client.LLMInvalidOutput, 502)):
        async def fail(*args, **kwargs):
            raise error("no")

        monkeypatch.setattr(llm, "complete", fail)
        assert client.post("/llm/complete", json=body).status_code == status
