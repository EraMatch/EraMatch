import asyncio
from pathlib import Path

import pytest

from app.core import ai_status


@pytest.fixture(autouse=True)
def reset(monkeypatch):
    monkeypatch.setattr(ai_status, "_state", "down")
    monkeypatch.setattr(ai_status, "_checked_at", float("-inf"))
    monkeypatch.setattr(ai_status, "_task", None)
    monkeypatch.setattr(ai_status, "RETRY_SECONDS", 0)


def answers(monkeypatch, *results):
    remaining = list(results)

    async def ping():
        await asyncio.sleep(0)
        return remaining.pop(0) if remaining else results[-1]

    monkeypatch.setattr(ai_status, "_ping", ping)


def test_waking_does_not_block_and_ends_ready(monkeypatch):
    answers(monkeypatch, False, True)

    async def scenario():
        ai_status.wake()
        assert ai_status.status() == "warming"
        await ai_status._task
        assert ai_status.status() == "ready"

    asyncio.run(scenario())


def test_down_after_the_warm_up_time(monkeypatch):
    answers(monkeypatch, False)
    monkeypatch.setattr(ai_status, "WARMUP_SECONDS", 0)

    async def scenario():
        ai_status.wake()
        await ai_status._task
        assert ai_status.status() == "down"

    asyncio.run(scenario())


def test_deploy_runs_on_push_only_and_ships_no_env_files():
    root = Path(__file__).parents[3]
    workflow = (root / ".github/workflows/deploy-ai-service.yml").read_text()
    triggers = workflow.split("\npermissions:")[0]
    assert "branches: [dev-sprint-9]" in triggers and "pull_request" not in triggers
    image = (root / "ai-service/modal_app.py").read_text()
    assert 'add_local_dir(\n            here, ' not in image and '"**/.env*"' in image
    assert "min_containers=0" in image
