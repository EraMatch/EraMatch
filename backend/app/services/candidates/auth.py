"""
Candidate Authentication Service.

Handles login, token validation, and profile access for candidates
(separate from recruiter/org user authentication).
"""
from datetime import timedelta
from uuid import UUID

from sqlalchemy import delete, func
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.core.config import settings
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    password_mark,
    verify_password,
)
from app.core.exceptions import UnauthorizedException, NotFoundException
from app.models import CandidateProfile, LoginAttempt, Organization
from app.schemas import TokenResponse
from app.services.login_limits import count_attempt, login_guard


class CandidateAuthService:    
    def __init__(self, session: AsyncSession):
        self.session = session

    async def login(self, username: str, password: str, ip: str | None = None) -> TokenResponse:
        async with login_guard(self.session, "candidate", username, ip):
            return await self._login(username, password)

    async def _login(self, username: str, password: str) -> TokenResponse:
        """
        Authenticate candidate by username or email and return JWT tokens.
        """
        candidate = await self._get_candidate_by_username(username)
        if not candidate:
            candidate = await self._get_candidate_by_email(username)

        if not candidate:
            raise UnauthorizedException("Invalid username or password")
        
        if not candidate.password_hash:
            raise UnauthorizedException("Password not set. Please contact support.")
        
        if not verify_password(password, candidate.password_hash):
            raise UnauthorizedException("Invalid username or password")
        
        # Create tokens with candidate_id as subject and user_type to distinguish
        access_token = create_access_token(
            subject=str(candidate.id),
            extra_data={"user_type": "candidate", "org_id": str(candidate.organization_id)}
        )
        refresh_token = create_refresh_token(
            subject=str(candidate.id), extra_data={"user_type": "candidate"}
        )
        
        return TokenResponse(
            access_token=access_token,
            refresh_token=refresh_token,
        )
    
    async def reset_links(self, email: str, ip: str | None = None) -> tuple[str, str, list[tuple[str, str, str]]] | None:
        """
        The reset email for this address: who it goes to, their name, and (company, username, link)
        for every account. Nothing when nobody has the address, the caller must not tell.
        """
        await count_attempt(self.session, "candidate_reset", email, ip)
        rows = await self.session.execute(
            select(CandidateProfile, Organization.organization_name)
            .join(Organization, Organization.id == CandidateProfile.organization_id)
            .where(
                func.lower(CandidateProfile.email) == email.strip().lower(),
                CandidateProfile.is_deleted == False,  # noqa: E712
                CandidateProfile.password_hash.is_not(None),
            )
            .order_by(CandidateProfile.created_at)
        )
        found = rows.all()
        if not found:
            return None
        accounts = []
        for person, company in found:
            token = create_access_token(
                subject=str(person.id),
                expires_delta=timedelta(minutes=15),
                extra_data={
                    "user_type": "candidate",
                    "type": "password_reset",
                    "pwf": password_mark(person.password_hash),
                },
            )
            link = f"{settings.CANDIDATE_URL.rstrip('/')}/reset-password?token={token}"
            accounts.append((company, person.username or person.email, link))
        return found[0][0].email, found[0][0].full_name, accounts

    async def reset_password(self, token: str, password: str) -> None:
        refused = UnauthorizedException("This link is no longer valid. Ask for a new one.")
        payload = decode_token(token) or {}
        if payload.get("type") != "password_reset" or payload.get("user_type") != "candidate":
            raise refused
        rows = await self.session.execute(
            select(CandidateProfile)
            .where(CandidateProfile.id == UUID(payload["sub"]), CandidateProfile.is_deleted == False)  # noqa: E712
            .with_for_update()
        )
        person = rows.scalar_one_or_none()
        if person is None or payload.get("pwf") != password_mark(person.password_hash):
            raise refused
        person.password_hash = hash_password(password)
        # people come here after wrong attempts, those must not lock them out of the new password
        names = [n.lower() for n in (person.username, person.email) if n]
        await self.session.execute(
            delete(LoginAttempt).where(LoginAttempt.kind == "candidate", LoginAttempt.name.in_(names))
        )
        await self.session.commit()

    async def refresh_tokens(self, refresh_token: str) -> TokenResponse:
        """Refresh access token using refresh token."""
        payload = decode_token(refresh_token)
        
        if not payload or payload.get("type") != "refresh" or payload.get("user_type") != "candidate":
            raise UnauthorizedException("Invalid refresh token")
        
        candidate_id = payload.get("sub")
        candidate = await self._get_candidate_by_id(UUID(candidate_id))
        
        if not candidate:
            raise UnauthorizedException("Candidate not found")
        
        access_token = create_access_token(
            subject=str(candidate.id),
            extra_data={"user_type": "candidate", "org_id": str(candidate.organization_id)}
        )
        new_refresh_token = create_refresh_token(
            subject=str(candidate.id), extra_data={"user_type": "candidate"}
        )
        
        return TokenResponse(
            access_token=access_token,
            refresh_token=new_refresh_token,
        )

    async def get_current_candidate(self, token: str) -> CandidateProfile:
        """Get candidate from access token."""
        payload = decode_token(token)
        
        if not payload or payload.get("type") != "access":
            raise UnauthorizedException("Invalid access token")
        
        # verify this is a candidate token
        if payload.get("user_type") != "candidate":
            raise UnauthorizedException("Invalid token type")
        
        candidate_id = payload.get("sub")
        candidate = await self._get_candidate_by_id(UUID(candidate_id))
        
        if not candidate:
            raise UnauthorizedException("Candidate not found")
        
        return candidate

    async def _get_candidate_by_username(self, username: str) -> CandidateProfile | None:
        """Get candidate by username."""
        statement = select(CandidateProfile).where(
            CandidateProfile.username == username,
            CandidateProfile.is_deleted == False
        )
        result = await self.session.execute(statement)
        return result.scalars().first()

    async def _get_candidate_by_email(self, email: str) -> CandidateProfile | None:
        """Get candidate by email (fallback when username is not set)."""
        statement = select(CandidateProfile).where(
            CandidateProfile.email == email,
            CandidateProfile.is_deleted == False
        )
        result = await self.session.execute(statement)
        return result.scalars().first()

    async def _get_candidate_by_id(self, candidate_id: UUID) -> CandidateProfile | None:
        """Get candidate by ID."""
        statement = select(CandidateProfile).where(
            CandidateProfile.id == candidate_id,
            CandidateProfile.is_deleted == False
        )
        result = await self.session.execute(statement)
        return result.scalar_one_or_none()
