"""Uploaded files are served only through short-lived signed links."""
import shutil
import uuid
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from app.core import media
from app.core.config import settings
from world import add_interview

BASE = "/api/v1"
FOLDER = Path("static/test-media")


@pytest.fixture
def uploaded():
    FOLDER.mkdir(parents=True, exist_ok=True)
    name = f"{uuid.uuid4().hex} cv.pdf"
    (FOLDER / name).write_bytes(b"private bytes")
    yield f"/static/test-media/{name}"
    shutil.rmtree(FOLDER)


def test_only_a_valid_link_serves_the_file(client, uploaded, monkeypatch):
    link = media.sign_media(uploaded)
    reply = client.get(link)
    assert reply.status_code == 200 and reply.content == b"private bytes"
    assert client.get(link, headers={"Range": "bytes=0-6"}).status_code == 206

    other = FOLDER / "other.pdf"
    other.write_bytes(b"other")
    url = urlsplit(link)
    query = parse_qs(url.query)
    later = int(query["exp"][0]) + 3600
    altered = [
        uploaded,
        f"{url.path}?exp={later}&sig={query['sig'][0]}",
        f"/static/test-media/other.pdf?{url.query}",
        link[:-1] + ("0" if link[-1] != "0" else "1"),
    ]
    for bad in altered:
        assert client.get(bad).status_code == 403, bad

    now = media.time.time()
    monkeypatch.setattr(media.time, "time", lambda: now + media.LINK_TTL + 600)
    assert client.get(link).status_code == 403


def test_outside_urls_are_left_alone():
    assert media.sign_media(None) is None
    assert media.sign_media("https://example.com/static/a.pdf") == "https://example.com/static/a.pdf"
    ours = media.sign_media(f"{settings.BACKEND_URL}/static/a.pdf")
    assert ours.startswith(f"{settings.BACKEND_URL}/static/a.pdf?exp=")


def test_links_are_given_only_inside_the_organization(client, db, two_orgs):
    mine, other = two_orgs
    mine.application.resume_url = "/static/cvs/mine/cv.pdf"
    db.add(mine.application)
    db.commit()
    add_interview(db, mine)
    profile = f"{BASE}/candidates/{mine.candidate.id}"

    for role in ("admin", "hr", "technical"):
        reply = client.get(profile, headers=mine.headers[role])
        assert reply.status_code == 200, reply.text
        assert reply.json()["resumeUrl"].startswith("/static/cvs/mine/cv.pdf?exp=")

    for headers in (other.headers["admin"], other.headers["hr"], mine.headers["candidate"], {}):
        reply = client.get(profile, headers=headers)
        assert reply.status_code in (401, 404, 422), reply.text
        assert "sig=" not in reply.text

    for suffix in ("responses", "assessment-responses"):
        url = f"{BASE}/interview/monitoring/{suffix}/{mine.candidate.id}"
        assert client.get(url, headers=other.headers["hr"]).json() == []
    videos = client.get(
        f"{BASE}/interview/monitoring/responses/{mine.candidate.id}", headers=mine.headers["hr"]
    ).json()
    assert "sig=" in videos[0]["video_url"]
