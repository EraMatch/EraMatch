"""a mail server for tests: the app sends over a real connection and the messages stay here."""
import asyncio
import email
from email import policy

import pytest_asyncio
from fastapi_mail import FastMail

from app.services import email as module


class Inbox:
    """speaks just enough smtp to receive a message. offers no tls and no login."""

    def __init__(self):
        self.messages, self.commands = [], []

    async def handle(self, reader, writer):
        async def say(line):
            writer.write(line.encode() + b"\r\n")
            await writer.drain()

        await say("220 test")
        while line := (await reader.readline()).decode().strip():
            command = line.split()[0].upper()
            self.commands.append(command)
            if command == "DATA":
                await say("354 go")
                raw = await reader.readuntil(b"\r\n.\r\n")
                self.messages.append(email.message_from_bytes(raw[:-3], policy=policy.default))
            await say("221 bye" if command == "QUIT" else "250 ok")
            if command == "QUIT":
                break
        writer.close()

    def to(self, address):
        """the html of every message for one person, oldest first."""
        return [m.get_body(("html",)).get_content() for m in self.messages if address in m["To"]]


@pytest_asyncio.fixture
async def inbox(monkeypatch):
    box = Inbox()
    server = await asyncio.start_server(box.handle, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    for name, value in {"SMTP_HOST": "127.0.0.1", "SMTP_PORT": port, "SMTP_USER": None, "SMTP_PASSWORD": None,
                        "SMTP_TLS": False, "CANDIDATE_URL": "https://candidates.test/"}.items():
        monkeypatch.setattr(module.settings, name, value)

    def connect():
        monkeypatch.setattr(module, "fast_mail", FastMail(module._connection()))

    connect()
    box.connect = connect
    yield box
    server.close()
