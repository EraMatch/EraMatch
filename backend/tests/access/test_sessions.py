"""Login attempt limits, single-use reset links and disabled accounts."""
from urllib.parse import parse_qs, urlparse

import pytest

from app.services import login_limits
from app.services.email import EmailService
from world import PASSWORD

BASE = "/api/v1"


def logins(world):
    return [
        ("/auth/admin/login", "email", world.org.admin_email),
        ("/auth/organization-user/login", "email", world.users["hr"].email),
        ("/candidate/login", "username", world.candidate.username),
    ]


@pytest.mark.parametrize("index", [0, 1, 2])
def test_login_attempts_are_limited_per_account(client, two_orgs, index):
    mine, other = two_orgs
    path, field, name = logins(mine)[index]
    for _ in range(login_limits.MAX_PER_ADDRESS):
        reply = client.post(BASE + path, json={field: name, "password": "wrong"})
        assert reply.status_code == 401
    blocked = client.post(BASE + path, json={field: name.upper(), "password": PASSWORD})
    assert blocked.status_code == 429 and blocked.headers["retry-after"]
    # the other organization is not affected
    path, field, name = logins(other)[index]
    assert client.post(BASE + path, json={field: name, "password": PASSWORD}).status_code == 200


def test_a_successful_login_resets_the_count(client, two_orgs):
    mine, _ = two_orgs
    path, field, name = logins(mine)[1]
    for _ in range(2):
        for _ in range(login_limits.MAX_PER_ADDRESS - 1):
            client.post(BASE + path, json={field: name, "password": "wrong"})
        assert client.post(BASE + path, json={field: name, "password": PASSWORD}).status_code == 200


@pytest.fixture
def mailbox(monkeypatch):
    links = []

    async def send(email, name, reset_link):
        links.append(parse_qs(urlparse(reset_link).query)["token"][0])

    monkeypatch.setattr(EmailService, "send_password_reset_email", staticmethod(send))
    return links


@pytest.mark.parametrize(
    "forgot,reset,account",
    [
        ("/auth/forgot-password", "/auth/reset-password", "admin"),
        ("/auth/organization-user/forgot-password", "/auth/organization-user/reset-password", "hr"),
    ],
)
def test_reset_links_work_once(client, two_orgs, mailbox, forgot, reset, account):
    mine, _ = two_orgs
    email = mine.org.admin_email if account == "admin" else mine.users["hr"].email
    for _ in range(2):
        client.post(BASE + forgot, json={"email": email})
    first, second = mailbox

    new = {"token": first, "password": "a-brand-new-password"}
    assert client.post(BASE + reset, json=new).status_code == 200
    assert client.post(BASE + reset, json=new).status_code == 401
    # an older link for the replaced password dies with it
    assert client.post(BASE + reset, json={**new, "token": second}).status_code == 401


def test_a_disabled_user_cannot_refresh(client, db, two_orgs):
    mine, _ = two_orgs
    signed_in = client.post(
        f"{BASE}/auth/organization-user/login",
        json={"email": mine.users["hr"].email, "password": PASSWORD},
    ).json()
    body = {"refresh_token": signed_in["refresh_token"]}
    assert client.post(f"{BASE}/auth/refresh", json=body).status_code == 200
    mine.users["hr"].status = "disabled"
    db.add(mine.users["hr"])
    db.commit()
    assert client.post(f"{BASE}/auth/refresh", json=body).status_code == 401
