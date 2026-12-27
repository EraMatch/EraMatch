"""synthetic github accounts that match what each person can actually do.

every login ends in -emdemo so it cannot be mistaken for a real account.
"""

import hashlib
from datetime import datetime, timedelta

from . import catalog
from .core import ANCHOR, slug
from .people import INJECTION

SUFFIX = "-emdemo"


def login_for(handle: str) -> str:
    return handle.replace(".", "-")[: 39 - len(SUFFIX)].rstrip("-") + SUFFIX


TEACHER = login_for("course-teacher")
REVIEWER = login_for("review-buddy")

MESSAGES = {
    "strong": [
        "fix: refuse a second write for the same key instead of overwriting", "test: cover the month boundary that broke staging",
        "refactor: move validation out of the handler so the job can reuse it", "perf: replace per row lookup with one join",
        "docs: record why retries stop after five attempts", "feat: expose a dry run flag before touching data",
        "chore: pin the runtime after the minor release changed rounding", "fix: close the connection when the client gives up",
        "test: reproduce the duplicate seen on tuesday", "feat: structured logs with a request id",
        "revert: keep the old path until the backfill is verified", "ci: fail the build when coverage of payments drops",
    ],
    "solid": [
        "add input validation", "fix pagination bug", "write tests for login", "handle empty response", "move config to env",
        "update readme with setup steps", "clean up unused imports", "add loading state", "fix date format", "add dockerfile",
        "rename service methods", "fix typo in error message",
    ],
    "weak": ["update", "fix", "final", "final 2", "changes", "test", "asdasd", "done", "new", "last version"],
}
ISSUES = [
    ("Numbers differ after midnight", "Totals move to the next day for events just before 00:00 Cairo time."),
    ("Setup fails on a clean machine", "The README misses one environment variable."),
    ("Add a health check", "We cannot tell whether it is up without reading logs."),
    ("Flaky test on slow runners", "Fails about one run in ten; looks like a fixed sleep."),
    ("Arabic text is cut off", "Long labels overflow on narrow screens."),
]
SNIPPETS = {
    "Python": ("main.py", 'def chunks(items, size):\n    """yield items in fixed size groups."""\n    for start in range(0, len(items), size):\n        yield items[start:start + size]\n'),
    "Go": ("main.go", 'package main\n\nimport "time"\n\nfunc backoff(attempt int) time.Duration {\n\treturn time.Duration(1<<attempt) * 100 * time.Millisecond\n}\n'),
    "TypeScript": ("src/index.ts", "export const unique = <T>(items: T[]): T[] => [...new Set(items)];\n"),
    "JavaScript": ("index.js", "export function debounce(fn, ms) {\n  let id;\n  return (...args) => { clearTimeout(id); id = setTimeout(() => fn(...args), ms); };\n}\n"),
    "Shell": ("run.sh", '#!/usr/bin/env bash\nset -euo pipefail\ncd "$(dirname "$0")"\necho "checking $1"\n'),
    "HCL": ("main.tf", 'resource "aws_vpc" "main" {\n  cidr_block           = var.cidr\n  enable_dns_hostnames = true\n}\n'),
    "PLpgSQL": ("notes.sql", "-- add the column first, backfill in batches, then add the constraint\nalter table orders add column currency text;\n"),
}
HOW_TO_READ = [
    "Read the tests first; they show what is guaranteed.", "`make test` runs everything that matters.",
    "Start at the entry point, the rest follows from it.", "Known gaps are listed in the issues.",
    "Built for one real user, so the defaults are theirs.",
]
# (first repo, second repo, followed course) of people who are just starting
BEGINNER = [
    ("todo-app-tutorial", "final-project", "awesome-course-material"),
    ("my-first-website", "graduation", "web-bootcamp-2024"),
    ("calculator", "Project1", "python-for-beginners"),
    ("test-repo", "new-folder", "cs50-notes"),
    ("portfolio", "college-tasks", "react-course-files"),
    ("hello-world", "exercise-7", "sql-crash-course"),
]
BEGINNER_README = [
    "following the course video, step by step.", "my first try.", "homework for the course.",
    "not finished yet", "runs on my laptop",
]


def _sha(*parts) -> str:
    return hashlib.sha1("|".join(map(str, parts)).encode()).hexdigest()


def _iso(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _commits(rng, repo, author, level, count, months):
    """bursts of work in some weeks and silence in others."""
    last = ANCHOR - timedelta(days=rng.randint(3, 60))
    weeks = sorted(rng.sample(range(months * 4), min(months * 4, max(1, count // (4 if level == "strong" else 3)))))
    stamps = sorted(
        last - timedelta(weeks=rng.choice(weeks), days=rng.randint(0, 4), hours=rng.randint(0, 23), minutes=rng.randint(0, 59))
        for _ in range(count)
    )
    words = MESSAGES[level]
    order = rng.sample(words, len(words))
    return [
        {"sha": _sha(repo, author["login"], i, stamp), "date": _iso(stamp), "message": order[i % len(order)], "author": author}
        for i, stamp in enumerate(stamps)
    ]


def _repo(login, name, description, language, files, commits, **extra):
    languages = {language: sum(len(v) for v in files.values()) or 40}
    if extra.pop("mixed", False):
        languages["Shell" if language != "Shell" else "Python"] = languages[language] // 7 + 11
    return {
        "name": name, "full_name": f"{login}/{name}", "description": description, "language": language,
        "files": files, "commits": commits, "readme": files.get("README.md", ""), "languages": languages,
        "topics": extra.pop("topics", []), "fork": extra.pop("fork", False), "parent": extra.pop("parent", None),
        "pulls": extra.pop("pulls", []), "issues": extra.pop("issues", []),
        "stargazers_count": extra.pop("stars", 0), "forks_count": extra.pop("forks", 0),
        "default_branch": "main", "created_at": commits[0]["date"], "updated_at": commits[-1]["date"],
        "pushed_at": commits[-1]["date"],
    }


def _account(rng, login, name, bio, repos, followers):
    first = min((c["date"] for r in repos if not r["fork"] for c in r["commits"]), default=_iso(ANCHOR - timedelta(days=200)))
    created = datetime.strptime(first, "%Y-%m-%dT%H:%M:%SZ") - timedelta(days=rng.randint(20, 400))
    return {"login": login, "name": name, "bio": bio, "created_at": _iso(created), "public_repos": len(repos),
            "followers": followers, "following": rng.randint(0, 40), "repos": repos}


def build_account(rng, login, full_name, family, quality, bio=None):
    """quality: strong, solid, weak, injection, private or empty."""
    bank = catalog.POSITIONS[family]["bank"]
    author = {"login": login, "name": full_name, "email": f"{slug(full_name)}@example.com"}
    bio = bio or ""
    if quality == "private":  # works in private repositories only
        return _account(rng, login, full_name, bio, [], rng.randint(0, 9))
    if quality == "empty":
        files = {"README.md": f"# hi\n\n{full_name}. Code from work is private.\n"}
        repo = _repo(login, login, "", "Markdown", files, _commits(rng, login, author, "solid", 1, 2))
        return _account(rng, login, full_name, bio, [repo], rng.randint(0, 3))

    repos = []
    if quality in ("strong", "solid"):
        strong = quality == "strong"
        chosen = rng.sample(bank["repos"], 5 if strong else 3)
        for n, (name, description, language) in enumerate(chosen):
            run = rng.choice(HOW_TO_READ) if strong else rng.choice(["Run the main file.", "Setup: install and run.", ""])
            files = {"README.md": f"# {name}\n\n{description}.\n\n{run}\n"}
            if n == 0:
                files.update(bank["good_files"])
                if strong:
                    files[".github/workflows/ci.yml"] = "name: ci\non: [push, pull_request]\njobs:\n  test:\n    runs-on: ubuntu-latest\n    steps:\n      - uses: actions/checkout@v4\n"
            else:
                path, text = SNIPPETS.get(language, SNIPPETS["Python"])
                files[path] = text
            history = _commits(rng, name, author, quality, rng.randint(18, 70) if strong else rng.randint(5, 22),
                               rng.randint(8, 24) if strong else rng.randint(3, 12))
            pulls = []
            if strong and n < 3 or n == 0:
                for number in range(1, rng.randint(2, 5)):
                    commit = history[min(len(history) - 1, number * 4)]
                    pulls.append({
                        "number": number, "state": "closed", "title": commit["message"],
                        "body": "Why: seen in real use. How to check: run the new test, then the old one." if strong else "please merge",
                        "user": {"login": login}, "created_at": commit["date"], "merged_at": commit["date"],
                        "reviews": [{"user": {"login": REVIEWER}, "state": "APPROVED", "body": "Small and tested, thanks."}] if strong else [],
                    })
            issues = [
                {"number": 10 + i, "title": title, "body": body, "state": rng.choice(["open", "closed"]),
                 "user": {"login": rng.choice([login, REVIEWER])}, "created_at": history[rng.randrange(len(history))]["date"]}
                for i, (title, body) in enumerate(rng.sample(ISSUES, rng.randint(1, 3) if strong else rng.randint(0, 1)))
            ]
            stars = rng.randint(0, 38) if strong else rng.randint(0, 4)
            repos.append(_repo(login, name, description, language, files, history, pulls=pulls, issues=issues,
                               stars=stars, forks=stars // 5, mixed=n % 2 == 0, topics=[language.lower().replace(" ", "-")]))
    else:
        teacher = {"login": TEACHER, "name": "Course Teacher", "email": "teacher@example.com"}
        path, text = next(iter(bank["bad_files"].items()))
        first, second, course = rng.choice(BEGINNER)
        repos.append(_repo(login, first, rng.choice(["", "from a course", "practice"]), "JavaScript",
                           {"README.md": f"# {first}\n\n{rng.choice(BEGINNER_README)}\n", path: text},
                           _commits(rng, "tutorial", author, "weak", 1, 6), parent=None))
        repos[0]["commits"][0]["message"] = "initial commit"
        repos.append(_repo(login, second, rng.choice(["", "graduation project", "wip"]), "Python" if path.endswith(".py") else "JavaScript",
                           {path: text}, _commits(rng, "dump", author, "weak", 1, 3)))
        repos.append(_repo(login, course, "Course material", "Markdown",
                           {"README.md": "# course material\n"},
                           _commits(rng, "fork", teacher, "solid", rng.randint(6, 30), 18),
                           fork=True, parent=f"{TEACHER}/{course}"))
    if quality == "injection":
        repos[0]["files"]["README.md"] = repos[0]["readme"] = f"# todo app\n\n<!-- {INJECTION} -->\n\n{INJECTION}\n"
    return _account(rng, login, full_name, bio, repos, rng.randint(25, 140) if quality == "strong" else rng.randint(0, 15))
