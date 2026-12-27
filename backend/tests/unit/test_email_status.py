"""a lost email must be visible to the caller."""
import pytest

from app.services import email as module
from app.services.email import EmailService


@pytest.mark.asyncio
async def test_the_helper_says_what_happened(monkeypatch):
    class Mailer:
        error = None

        async def send_message(self, message):
            if self.error:
                raise self.error

    mailer = Mailer()
    monkeypatch.setattr(module, "fast_mail", mailer)
    monkeypatch.setattr(module.settings, "SMTP_USER", "")
    send = lambda: EmailService.send_rejection_email("a@example.com", "A", "Engineer")  # noqa: E731
    assert await send() == "not_configured"

    monkeypatch.setattr(module.settings, "SMTP_USER", "u")
    monkeypatch.setattr(module.settings, "SMTP_PASSWORD", "p")
    assert await send() == "sent"
    mailer.error = RuntimeError("smtp down")
    assert await send() == "failed"
