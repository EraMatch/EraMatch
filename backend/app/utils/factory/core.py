"""dataset container and the deterministic helpers everything else uses."""

import hashlib
import json
import random
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from uuid import NAMESPACE_URL, UUID, uuid5

# fixed "today" so a seed always gives the same timestamps
ANCHOR = datetime(2026, 12, 20, 12, 0, 0)


def day(month: int, date: int, hour: int = 9) -> datetime:
    return datetime(2026, month, date, hour)


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", ".", text.lower()).strip(".")


@dataclass
class Dataset:
    seed: int
    profile: str
    rows: dict = field(default_factory=dict)
    results: dict = field(default_factory=dict)  # progress_id -> result columns
    events: list = field(default_factory=list)
    github: dict = field(default_factory=dict)  # login -> account
    records: list = field(default_factory=list)  # one per candidate stage, what was intended
    cvs: list = field(default_factory=list)
    conditions: dict = field(default_factory=dict)  # progress_id -> outside faults
    cases: list = field(default_factory=list)  # states profile only
    consents: list = field(default_factory=list)  # recording consent, one per person who recorded
    today: datetime = ANCHOR

    def uid(self, *key) -> UUID:
        return uuid5(NAMESPACE_URL, f"factory:{self.seed}:" + ":".join(map(str, key)))

    def rng(self, *key) -> random.Random:
        return random.Random(f"{self.seed}:" + ":".join(map(str, key)))

    def add(self, table: str, **row) -> dict:
        self.rows.setdefault(table, []).append(row)
        return row

    def checksum(self) -> str:
        body = [self.rows, self.results, self.events, self.github, self.records, self.cvs, self.cases, self.consents]
        text = json.dumps(body, sort_keys=True, default=str, ensure_ascii=False)
        return hashlib.sha256(text.encode()).hexdigest()


def move_to(ds: Dataset, today: datetime) -> None:
    """move the whole timeline so it ends today. cv and commit dates stay as written."""
    days = timedelta(days=(today.date() - ds.today.date()).days)
    for row in [r for rows in ds.rows.values() for r in rows] + [*ds.results.values(), *ds.events, *ds.consents]:
        for column, value in row.items():
            if isinstance(value, datetime):
                row[column] = value + days
    for hire in ds.rows.get("hires", []):
        hire["start_date"] += days
    ds.today += days


def later(rng, start: datetime, low_minutes: int, high_minutes: int) -> datetime:
    return start + timedelta(minutes=rng.randint(low_minutes, high_minutes))


CONSENT_VERSION = "2026-12"


def cv_sentences(parsed: dict) -> set[str]:
    """the free text of a cv, one entry per written line."""
    out = {parsed["summary"], parsed["graduation_project"]}
    out.update(b for job in parsed["work_history"] for b in job["bullets"])
    out.update(p["description"] for p in parsed["projects"])
    return out


def similarity(a: set, b: set) -> float:
    return len(a & b) / len(a | b)
