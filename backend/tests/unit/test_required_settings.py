"""Startup settings, token types and reset link logging."""
import subprocess
import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, check_required_settings, settings
from app.core.exceptions import UnauthorizedException
from app.core.security import create_access_token, create_refresh_token
from app.main import app
from app.services import email
from app.services.auth import AuthService
from app.services.candidates.auth import CandidateAuthService

GOOD = {"DATABASE_URL": "postgresql+asyncpg://u@h/d", "SECRET_KEY": "s" * 32, "WEBHOOK_SECRET": "w" * 32}
MASTER = Path(__file__).resolve().parents[3] / "master-portal" / "backend"


def test_complete_settings_are_accepted():
    check_required_settings(Settings(_env_file=None, **GOOD))


@pytest.mark.parametrize(
    "name,value",
    [
        ("DATABASE_URL", ""),
        ("SECRET_KEY", ""),
        ("SECRET_KEY", "short"),
        ("SECRET_KEY", "change-me-in-production"),
        ("WEBHOOK_SECRET", ""),
        ("WEBHOOK_SECRET", "shared-secret-change-me"),
    ],
)
def test_missing_or_published_secrets_are_refused(name, value):
    with pytest.raises(RuntimeError, match=name):
        check_required_settings(Settings(_env_file=None, **{**GOOD, name: value}))


def test_the_app_does_not_start_without_a_secret(monkeypatch):
    monkeypatch.setattr(settings, "SECRET_KEY", "")
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        with TestClient(app):
            pass


def _wrong_tokens(kind):
    subject, org = uuid4(), str(uuid4())
    recruiter = {"role": "admin", "org_id": org}
    candidate = {"user_type": "candidate", "org_id": org}
    all_of_them = {
        "recruiter_access": create_access_token(subject, extra_data=recruiter),
        "recruiter_refresh": create_refresh_token(subject, extra_data=recruiter),
        "candidate_access": create_access_token(subject, extra_data=candidate),
        "candidate_refresh": create_refresh_token(subject, extra_data=candidate),
        "reset": create_access_token(subject, extra_data={**recruiter, "type": "password_reset"}),
    }
    return [token for name, token in all_of_them.items() if name != kind]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "kind,call",
    [
        ("recruiter_access", lambda s, t: AuthService(s).get_current_user(t)),
        ("recruiter_refresh", lambda s, t: AuthService(s).refresh_tokens(t)),
        ("candidate_access", lambda s, t: CandidateAuthService(s).get_current_candidate(t)),
        ("candidate_refresh", lambda s, t: CandidateAuthService(s).refresh_tokens(t)),
    ],
)
async def test_each_token_type_is_accepted_only_where_it_belongs(kind, call):
    # an account exists for any id, so only the token type can refuse
    session = MagicMock()
    session.get = AsyncMock()
    session.execute = AsyncMock()
    for token in _wrong_tokens(kind):
        with pytest.raises(UnauthorizedException):
            await call(session, token)
    session.get.assert_not_called()
    session.execute.assert_not_called()


@pytest.mark.asyncio
async def test_email_bodies_are_not_logged(monkeypatch, caplog):
    monkeypatch.setattr(settings, "SMTP_USER", None)
    caplog.set_level("DEBUG")
    await email.EmailService.send_password_reset_email("a@example.test", "A", "http://x/reset?token=abc123")
    assert "abc123" not in caplog.text


def test_master_portal_has_no_default_admin_password(tmp_path):
    script = f"""
import sys; sys.path.insert(0, {str(MASTER)!r})
from config import Settings, check_required_settings
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from database import seed_admin
from hashing import hash_password, verify_password
from models import Base, MasterUser

for key in ("", "master-portal-change-me-in-production"):
    try:
        check_required_settings(Settings(_env_file=None, SECRET_KEY=key))
        raise SystemExit("weak key accepted")
    except RuntimeError:
        pass

engine = create_engine("sqlite://")
Base.metadata.create_all(engine)
with Session(engine) as s:
    for password in ("", "1234"):
        try:
            seed_admin(s, MasterUser, password)
            raise SystemExit("weak password accepted")
        except RuntimeError:
            pass
    s.add(MasterUser(username="admin", password_hash=hash_password("1234"))); s.commit()
    seed_admin(s, MasterUser, "a-long-new-password")
    admin = s.query(MasterUser).one()
    assert not verify_password("1234", admin.password_hash)
"""
    env = {"DATABASE_URL": "postgresql://u@127.0.0.1:1/d", "PATH": "/usr/bin:/bin"}
    result = subprocess.run([sys.executable, "-c", script], env=env, cwd=tmp_path, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
