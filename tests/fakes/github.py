"""local github rest server for the synthetic accounts.

point the app at it with GITHUB_API_URL. accounts come from the factory's github.json.
run: python tests/fakes/github.py path/to/github.json --port 9010
"""

import argparse
import base64
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from server import Fake  # noqa: E402

NOT_FOUND = (404, {"message": "Not Found"}, {})


def _page(items, query):
    size = min(int(query.get("per_page", 30)), 100)
    page = int(query.get("page", 1))
    return items[(page - 1) * size : page * size]


def _events(account):
    out = []
    for repo in account["repos"]:
        ref = {"name": repo["full_name"]}
        for commit in repo["commits"]:
            if commit["author"]["login"] == account["login"]:
                out.append({"id": commit["sha"][:12], "type": "PushEvent", "repo": ref, "created_at": commit["date"],
                            "payload": {"size": 1, "ref": "refs/heads/main",
                                        "commits": [{"sha": commit["sha"], "message": commit["message"]}]}})
        for pull in repo["pulls"]:
            out.append({"id": f"pr-{repo['name']}-{pull['number']}", "type": "PullRequestEvent", "repo": ref,
                        "created_at": pull["created_at"],
                        "payload": {"action": "closed", "pull_request": {"title": pull["title"], "created_at": pull["created_at"]}}})
    return sorted(out, key=lambda e: e["created_at"], reverse=True)


class FakeGitHub(Fake):
    def __init__(self, accounts: dict):
        self.accounts = accounts
        self.rate_limited = False

    def handle(self, method, path, query, body, headers):
        if self.rate_limited:
            reset = str(int(time.time()) + 60)
            return 403, {"message": "API rate limit exceeded"}, {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": reset}
        parts = [p for p in path.split("/") if p]
        if method == "POST" and parts == ["graphql"]:
            account = self.accounts.get((body.get("variables") or {}).get("login"))
            if not account:
                return 200, {"data": {"user": None}}, {}
            total = sum(1 for e in _events(account))
            return 200, {"data": {"user": {"contributionsCollection": {"contributionCalendar": {"totalContributions": total}}}}}, {}
        if method != "GET" or len(parts) < 2:
            return NOT_FOUND
        if parts[0] == "users":
            return self._user(parts[1], parts[2:], query)
        if parts[0] == "repos" and len(parts) >= 3:
            account = self.accounts.get(parts[1])
            repo = next((r for r in account["repos"] if r["name"] == parts[2]), None) if account else None
            if not repo:
                return NOT_FOUND
            status, found, extra = self._repo(account, repo, parts[3:], query)
            if "raw" in (headers.get("Accept") or "") and "encoding" in found:  # the analysis asks for the file itself
                found = base64.b64decode(found["content"])
            return status, found, extra
        return NOT_FOUND

    def _user(self, login, rest, query):
        account = self.accounts.get(login)
        if not account:
            return NOT_FOUND
        if not rest:
            keys = ("login", "name", "bio", "created_at", "public_repos", "followers", "following")
            return 200, {**{k: account[k] for k in keys}, "type": "User", "html_url": f"https://github.com/{login}"}, {}
        if rest == ["repos"]:
            return 200, _page([self._summary(account, r) for r in account["repos"]], query), {}
        if rest == ["events", "public"]:
            return 200, _page(_events(account), query), {}
        return NOT_FOUND

    def _summary(self, account, repo):
        keys = ("name", "full_name", "description", "language", "topics", "fork", "stargazers_count",
                "forks_count", "default_branch", "created_at", "updated_at", "pushed_at")
        out = {k: repo[k] for k in keys}
        out.update(owner={"login": account["login"]}, html_url=f"https://github.com/{repo['full_name']}",
                   size=max(1, sum(map(len, repo["files"].values())) // 1024), private=False)
        if repo["parent"]:
            out["parent"] = {"full_name": repo["parent"]}
        return out

    def _repo(self, account, repo, rest, query):
        if not rest:
            return 200, self._summary(account, repo), {}
        if rest == ["readme"]:
            return self._file(repo, "README.md")
        if rest == ["languages"]:
            return 200, repo["languages"], {}
        if rest == ["commits"]:
            author = query.get("author")
            commits = [c for c in reversed(repo["commits"]) if not author or c["author"]["login"] == author]
            return 200, _page([
                {"sha": c["sha"], "author": {"login": c["author"]["login"]},
                 "commit": {"message": c["message"],
                            "author": {"name": c["author"]["name"], "email": c["author"]["email"], "date": c["date"]}}}
                for c in commits], query), {}
        if rest == ["issues"]:
            return 200, _page(repo.get("issues", []), query), {}
        if rest == ["pulls"]:
            return 200, _page(repo["pulls"], query), {}
        if len(rest) == 3 and rest[0] == "pulls" and rest[2] == "reviews":
            pull = next((p for p in repo["pulls"] if str(p["number"]) == rest[1]), None)
            return (200, pull["reviews"], {}) if pull else NOT_FOUND
        if len(rest) == 3 and rest[:2] == ["git", "trees"]:
            if rest[2] not in (repo["default_branch"], repo["commits"][-1]["sha"]):
                return NOT_FOUND
            tree = [{"path": p, "type": "blob", "size": len(t)} for p, t in sorted(repo["files"].items())]
            return 200, {"sha": repo["commits"][-1]["sha"], "tree": tree, "truncated": False}, {}
        if rest[0] == "contents" and len(rest) > 1:
            return self._file(repo, "/".join(rest[1:]))
        return NOT_FOUND

    def _file(self, repo, path):
        text = repo["files"].get(path)
        if text is None:
            return NOT_FOUND
        return 200, {"name": path.rsplit("/", 1)[-1], "path": path, "type": "file", "size": len(text),
                     "encoding": "base64", "content": base64.b64encode(text.encode()).decode()}, {}


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("world", type=Path)
    args.add_argument("--port", type=int, default=9010)
    opts = args.parse_args()
    fake = FakeGitHub(json.loads(opts.world.read_text())).start(opts.port)
    print(fake.url, flush=True)
    while True:
        time.sleep(3600)
