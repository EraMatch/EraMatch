"""emails go over a real connection to a small mail server, with and without tls."""
import pytest

from app.services import email as module
from app.services.email import EmailService
from tests.inbox import inbox  # noqa: F401


@pytest.mark.asyncio
async def test_a_test_inbox_needs_no_login(inbox):
    assert await EmailService.send_rejection_email("mona@mail.example.com", "Mona", "Engineer") == "sent"
    assert "<mona@mail.example.com>" in inbox.messages[0]["To"]


@pytest.mark.asyncio
async def test_the_login_link_opens_the_candidate_portal(inbox):
    await EmailService.send_group_credentials_email("a@mail.example.com", "A", "Group", "pw", "g", "user")
    assert 'href="https://candidates.test/login"' in inbox.to("a@mail.example.com")[0]


@pytest.mark.asyncio
async def test_a_password_is_never_sent_without_tls(inbox, monkeypatch):
    monkeypatch.setattr(module.settings, "SMTP_USER", "u")
    monkeypatch.setattr(module.settings, "SMTP_PASSWORD", "p")
    inbox.connect()
    assert await EmailService.send_rejection_email("a@mail.example.com", "A", "Engineer") == "sent"
    assert "AUTH" not in inbox.commands

    monkeypatch.setattr(module.settings, "SMTP_TLS", True)  # the server has no tls, so nothing may be sent
    inbox.connect()
    assert await EmailService.send_rejection_email("a@mail.example.com", "A", "Engineer") == "failed"
    assert "AUTH" not in inbox.commands and len(inbox.messages) == 1
