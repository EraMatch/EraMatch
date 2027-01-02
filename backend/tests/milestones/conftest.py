"""
Milestone tests: whole paths over http with real tokens, a real postgres and a fake ai.

Set MIGRATION_TEST_SERVER like for tests/database. Nothing here needs a network.
"""
import functools
import os
import socket
import subprocess
import sys
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import bcrypt
import httpx
import pytest
import pytest_asyncio

from tests.database.conftest import World, database_url, db, outbox, sessions, world  # noqa: F401

ROOT = Path(__file__).resolve().parents[3]
sys.path.append(str(ROOT / "tests" / "fakes"))

from llm import FakeLLM  # noqa: E402

PASSWORD = uuid.uuid4().hex


def postgres_server() -> str:
    return os.environ["MIGRATION_TEST_SERVER"]
API = "http://test/api/v1"


def pytest_ignore_collect(collection_path, config):
    return True if not os.getenv("MIGRATION_TEST_SERVER") and collection_path.name.startswith("test_") else None


@asynccontextmanager
async def client_for(sessions):
    """The real app. Only the database is swapped, so tokens and roles are checked for real."""
    from app.api import deps
    from app.main import app

    async def get_db():
        async with sessions() as session:
            yield session

    app.dependency_overrides[deps.get_db] = get_db
    try:
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url=API) as client:
            yield client
    finally:
        app.dependency_overrides.clear()


async def sign_in(client, path: str, **login) -> dict:
    """Log in like a portal does and return the auth header."""
    response = await client.post(path, json=login)
    assert response.status_code == 200, f"{path}: {response.text}"
    body = response.json()
    token = body.get("access_token") or body.get("token") or body["tokens"]["access_token"]
    return {"Authorization": f"Bearer {token}"}


@functools.cache
def password_hash() -> str:
    # the lowest cost, so the many sign ins stay quick
    return bcrypt.hashpw(PASSWORD.encode(), bcrypt.gensalt(4)).decode()


class Portal:
    """One world and its signed in people: await portal.hr("get", "/path")."""

    def __init__(self, client, world):
        self.client, self.world, self.headers = client, world, {}

    async def open(self):
        w = self.world
        hashed = password_hash()
        for user in (w.hr, w.other_hr, w.tech):
            user.password_hash = hashed
        w.org.admin_password_hash = hashed
        await w.db.commit()
        self.headers["admin"] = await sign_in(self.client, "/auth/admin/login", email=w.org.admin_email, password=PASSWORD)
        for role, user in (("hr", w.hr), ("other_hr", w.other_hr), ("tech", w.tech)):
            self.headers[role] = await sign_in(
                self.client, "/auth/organization-user/login", email=user.email, password=PASSWORD
            )
        return self

    async def candidate(self, person) -> dict:
        person.profile.password_hash = password_hash()
        await self.world.db.commit()
        return await sign_in(self.client, "/candidate/login", username=person.profile.email, password=PASSWORD)

    async def call(self, who, method, path, expect: int | None = 200, **kwargs):
        headers = who if isinstance(who, dict) else self.headers.get(who, {})
        response = await self.client.request(method, path, headers=headers, **kwargs)
        if expect is not None:
            assert response.status_code == expect, f"{method} {path} -> {response.status_code} {response.text[:300]}"
        return response

    @property
    def results(self) -> str:
        return f"/recruiter/groups/{self.world.group.id}/results"


@pytest_asyncio.fixture
async def client(sessions):
    async with client_for(sessions) as http:
        yield http


@pytest_asyncio.fixture
async def portal(client, world):
    return await Portal(client, world).open()


@pytest_asyncio.fixture
async def elsewhere(client, db, outbox):
    """A second organization with the same shape."""
    other = await World(db).build()
    return await Portal(client, other).open()


# ── the ai service in its own process, in front of the fake models ───────────


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


LAUNCH = """
import sys, uvicorn
from fastapi import Depends, FastAPI
from routers import llm
from service_auth import require_service
app = FastAPI()
app.include_router(llm.router, prefix="/llm", dependencies=[Depends(require_service)])
uvicorn.run(app, host="127.0.0.1", port=int(sys.argv[1]), log_level="warning")
"""


@pytest.fixture(scope="session")
def ai_service():
    """(url, service key, fake). The fake answers as both nvidia and ollama."""
    with FakeLLM(hang_seconds=1.5) as fake:
        key, port = uuid.uuid4().hex * 2, _free_port()
        env = {
            **os.environ,
            "PYTHONPATH": str(ROOT / "ai-service"),
            "AI_SERVICE_KEY": key,
            "WEBHOOK_SECRET": uuid.uuid4().hex,
            "BACKEND_API_URL": "",
            "CELERY_BROKER_URL": "redis://127.0.0.1:1/0",  # needed to start, never reached
            "NVIDIA_API_KEY": "fake",
            "NVIDIA_BASE_URL": f"{fake.url}/v1",
            "NVIDIA_GRADING_A_MODEL": "model-a",
            "NVIDIA_GRADING_B_MODEL": "model-b",
            "OLLAMA_HOST": fake.url,
            "OLLAMA_API_KEY": "",
            "OLLAMA_MODEL": "model-c",
            "OLLAMA_GRADING_B_MODEL": "model-d",
            "LLM_NVIDIA_RPM": "0",
            "LLM_RETRY_BASE_SECONDS": "0",
            "LLM_TIMEOUT_SECONDS": "1",
        }
        process = subprocess.Popen([sys.executable, "-c", LAUNCH, str(port)], env=env, cwd=ROOT / "ai-service")
        url = f"http://127.0.0.1:{port}"
        try:
            for _ in range(200):
                assert process.poll() is None, "the ai service did not start"
                try:
                    httpx.get(f"{url}/docs", timeout=1)
                    break
                except httpx.HTTPError:
                    time.sleep(0.05)
            yield url, key, fake
        finally:
            process.terminate()
            process.wait(timeout=10)


@pytest.fixture
def ai(ai_service, sessions, monkeypatch):
    """The fake models, reached through the backend's real client."""
    from app.core.config import settings

    url, key, fake = ai_service
    monkeypatch.setattr(settings, "AI_SERVICE_URL", url)
    monkeypatch.setattr(settings, "AI_SERVICE_KEY", key)
    fake.modes, fake.custom, fake.calls = [], [], []
    return fake
