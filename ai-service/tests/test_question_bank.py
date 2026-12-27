"""bank generation endpoints with a stubbed model."""
import sys
import types
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from routers import question_import  # noqa: E402
from services import question_llm  # noqa: E402

app = FastAPI()
app.include_router(question_import.router)
client = TestClient(app)

CELL = {"skill": "python", "level": "Easy", "type": "mcq"}


def stub(monkeypatch, data):
    seen = []

    async def complete(task, messages, schema=None, organization_id=None):
        seen.append((task, organization_id, messages[0]["content"]))
        return types.SimpleNamespace(data=data)

    monkeypatch.setattr(question_llm.llm_client, "complete", complete)
    return seen


def test_generate_one_uses_the_task_and_organization(monkeypatch):
    seen = stub(monkeypatch, {"text": "q", "options": ["a", "b"], "correct_answer": 0})
    response = client.post("/bank/generate-one", json={"cell": CELL, "note": "make it shorter"}, headers={"X-Organization-Id": "org1"})
    assert response.json()["question"]["text"] == "q"
    task, organization, prompt = seen[0]
    assert (task, organization) == ("question_generation", "org1")
    assert "python" in prompt and "make it shorter" in prompt


def test_incomplete_answer_is_an_error_not_a_question(monkeypatch):
    stub(monkeypatch, {"text": "q"})
    assert client.post("/bank/generate-one", json={"cell": CELL}).status_code == 502


def test_critic_returns_problems(monkeypatch):
    stub(monkeypatch, {"problems": ["two options are right"]})
    response = client.post("/bank/critic", json={"question": {"text": "q"}})
    assert response.json() == {"problems": ["two options are right"]}


def test_missing_checks_are_never_padded():
    rubric = "Explains that an index speeds up reads\nNames the cost on writes"
    checks = question_import._normalize_rubric_checks({"checks": []}, {"text": "q", "rubric": rubric})
    assert 0 < len(checks) < 4
    assert not any("criterion" in c["check"] for c in checks)
