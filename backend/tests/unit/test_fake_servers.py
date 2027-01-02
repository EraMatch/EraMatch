import base64
import json
import sys
from pathlib import Path

import httpx
import pytest

sys.path.append(str(Path(__file__).resolve().parents[3] / "tests" / "fakes"))

from github import FakeGitHub  # noqa: E402
from llm import REPLIES, FakeLLM  # noqa: E402

from app.utils.factory import expected  # noqa: E402
from app.utils.factory.generate import build  # noqa: E402


@pytest.fixture(scope="module")
def data():
    return build(7, "story")


@pytest.fixture(scope="module")
def github(data):
    with FakeGitHub(data.github) as fake:
        yield fake


@pytest.fixture
def llm(data):
    with FakeLLM(expected.grading_book(data), hang_seconds=1) as fake:
        yield fake


def test_github_serves_an_account(data, github):
    login = next(n for n in data.github if n.startswith("mariam"))
    with httpx.Client(base_url=github.url) as client:
        assert client.get(f"/users/{login}").json()["login"] == login
        repos = client.get(f"/users/{login}/repos?per_page=100").json()
        repo = repos[0]["full_name"]
        branch = repos[0]["default_branch"]
        tree = client.get(f"/repos/{repo}/git/trees/{branch}?recursive=1").json()["tree"]
        content = client.get(f"/repos/{repo}/contents/{tree[0]['path']}").json()["content"]
        assert base64.b64decode(content)
        raw = {"Accept": "application/vnd.github.v3.raw"}
        for path in (f"contents/{tree[0]['path']}", "readme"):
            encoded = client.get(f"/repos/{repo}/{path}").json()["content"]
            assert client.get(f"/repos/{repo}/{path}", headers=raw).content == base64.b64decode(encoded)
        assert client.get(f"/repos/{repo}/commits").json()[0]["commit"]["author"]["email"].endswith("example.com")
        assert client.get(f"/repos/{repo}/pulls").json()
        assert client.get(f"/users/{login}/events/public").json()[0]["type"]
        assert client.get("/users/nobody-here").status_code == 404
        github.rate_limited = True
        assert client.get(f"/users/{login}").status_code == 403
        github.rate_limited = False


def test_weak_and_borrowed_accounts_show_it(data):
    weak = next(a for n, a in data.github.items() if n.startswith("kareem"))
    assert any(r["fork"] for r in weak["repos"])
    assert sum(len(r["commits"]) for r in weak["repos"] if not r["fork"]) == 2
    tamer = next(c for c in data.rows["candidate_profiles"] if c["full_name"].startswith("Tamer"))
    owner = data.github[tamer["github_url"].rsplit("/", 1)[-1]]
    assert owner["name"] != tamer["full_name"]


def _ask(url, path="/v1/chat/completions", task="ranking", text="hi", **headers):
    body = {"model": "m", "messages": [{"role": "user", "content": text}], "stream": False}
    return httpx.post(url + path, json=body, headers={"X-Task": task, **headers}, timeout=0.5)


def _content(response):
    data = response.json()
    return (data.get("choices", [data])[0])["message"]["content"]


@pytest.mark.parametrize("path", ["/v1/chat/completions", "/api/chat"])
@pytest.mark.parametrize("task", [t for t in REPLIES if t != "default"])
def test_every_task_has_a_success_and_every_failure(llm, path, task):
    assert json.loads(_content(_ask(llm.url, path, task))) is not None
    llm.set_mode("rate_limit", task, times=1)
    assert _ask(llm.url, path, task).status_code == 429
    assert _ask(llm.url, path, task).status_code == 200
    llm.set_mode("timeout", task, times=1)
    with pytest.raises(httpx.ReadTimeout):
        _ask(llm.url, path, task)
    for mode in ("invalid_json", "cut_off"):
        with pytest.raises(ValueError):
            json.loads(_content(_ask(llm.url, path, task, **{"X-Fake-Mode": mode})))


def test_grading_quotes_come_from_the_answer(llm, data):
    answer = next(e for e in expected.grading_book(data) if any(c["verdict"] == "met" for c in e["checks"]))
    prompt = f"Grade this answer:\n{answer['text']}"
    good = json.loads(_content(_ask(llm.url, task="grading_a", text=prompt)))["checks"]
    assert all(c["quote"] in answer["text"] for c in good) and any(c["verdict"] == "met" for c in good)
    llm.set_mode("wrong_quote")
    bad = json.loads(_content(_ask(llm.url, task="grading_b", text=prompt)))["checks"]
    assert all(c["quote"] not in answer["text"] for c in bad)
