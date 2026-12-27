from uuid import UUID
from sqlmodel.ext.asyncio.session import AsyncSession
from sqlmodel import select, update

from app.core.security import verify_password, hash_password, create_access_token, create_refresh_token, decode_token
from app.core.exceptions import UnauthorizedException
from app.models import User, Organization, OrganizationUser
from app.schemas import TokenResponse, AdminLoginResponse, AdminLoginResponseUser, ForgotPasswordRequest, ResetPasswordRequest
from app.core.config import settings
import asyncio
import hashlib
import logging
from datetime import timedelta, datetime
from fastapi import HTTPException
from app.services.email import EmailService
from app.services.login_limits import login_guard

logger = logging.getLogger(__name__)


def _password_mark(password_hash: str) -> str:
    """Ties a reset link to the password it replaces, so it works once."""
    return hashlib.sha256((password_hash or "").encode()).hexdigest()[:16]


class AuthService:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def admin_login(self, email: str, password: str, ip: str | None = None) -> AdminLoginResponse:
        async with login_guard(self.session, "admin", email, ip):
            return await self._admin_login(email, password)

    async def _admin_login(self, email: str, password: str) -> AdminLoginResponse:
        """
        Authenticate organization admin and return token + user info.
        Uses direct DB connection.
        """
        # 1. Fetch Organization by admin_email
        try:
            query = select(Organization).where(Organization.admin_email == email)
            result = await self.session.execute(query)
            org = result.scalar_one_or_none()
        except Exception as e:
            logger.error(f"DB error during admin login: {e}")
            raise UnauthorizedException("Authentication service unavailable")

        if not org:
            raise UnauthorizedException("Invalid email or password")

        # 2. Check if organization exists and is active
        if org.is_deleted:
            raise UnauthorizedException("Invalid email or password")
        
        if str(org.subscription_status or "").lower() != "active":
            raise UnauthorizedException("Organization account is not active")

        # 3. Verify password
        if not verify_password(password, org.admin_password_hash or ""):
            raise UnauthorizedException("Invalid email or password")

        # 4. Generate JWTs
        org_id = org.id
        extra_data = {"role": "admin", "org_id": str(org_id)}
        access_token = create_access_token(subject=org_id, extra_data=extra_data)
        refresh_token = create_refresh_token(subject=org_id, extra_data=extra_data)

        # 5. Build response
        return AdminLoginResponse(
            success=True,
            access_token=access_token,
            token=access_token,  # Support for older frontend
            refresh_token=refresh_token,
            user=AdminLoginResponseUser(
                user_id=org_id,
                organization_id=org_id,
                full_name=org.organization_name,
                role="admin"
            )
        )

    async def organization_user_login(
        self, email: str, password: str, ip: str | None = None
    ) -> AdminLoginResponse:
        async with login_guard(self.session, "recruiter", email, ip):
            return await self._organization_user_login(email, password)

    async def _organization_user_login(self, email: str, password: str) -> AdminLoginResponse:
        """
        Authenticate organization user (HR/Technical recruiter) and return token + user info.
        Uses OrganizationUser model with email and password_hash.
        """
        # 1. Fetch OrganizationUser by email
        try:
            query = select(OrganizationUser).where(OrganizationUser.email == email)
            result = await self.session.execute(query)
            user = result.scalar_one_or_none()
        except Exception as e:
            logger.error(f"DB error during organization user login: {e}")
            raise UnauthorizedException("Authentication service unavailable")

        if not user:
            raise UnauthorizedException("Invalid email or password")

        # 2. Check if user exists and is active
        if user.is_deleted:
            raise UnauthorizedException("Invalid email or password")
        
        if str(user.status or "").lower() != "active":
            raise UnauthorizedException("User account is not active")

        # 3. Verify password
        if not verify_password(password, user.password_hash or ""):
            raise UnauthorizedException("Invalid email or password")

        # 4. Generate JWTs
        user_id = user.id
        extra_data = {
            "role": user.role, 
            "org_id": str(user.organization_id)
        }
        access_token = create_access_token(subject=user_id, extra_data=extra_data)
        refresh_token = create_refresh_token(subject=user_id, extra_data=extra_data)

        # 5. Update last login timestamp
        user.last_login_at = datetime.utcnow()
        self.session.add(user)
        await self.session.commit()

        # 6. Build response
        full_name = f"{user.first_name} {user.last_name}".strip()
        return AdminLoginResponse(
            success=True,
            access_token=access_token,
            token=access_token,  # Support for older frontend
            refresh_token=refresh_token,
            user=AdminLoginResponseUser(
                user_id=user_id,
                organization_id=user.organization_id,
                full_name=full_name,
                role=user.role
            )
        )

    async def forgot_password(self, email: str) -> bool:
        """
        Request a password reset. Sends an email (logged to console for now).
        """
        # 1. Fetch Organization by admin_email
        query = select(Organization).where(Organization.admin_email == email)
        result = await self.session.execute(query)
        org = result.scalar_one_or_none()

        if not org:
            # We return True even if email not found to prevent user enumeration
            logger.info(f"Password reset requested for non-existent email: {email}")
            return True
            
        org_id = org.id

        # 2. Generate a sensitive token (short lived: 15 mins)
        token = create_access_token(
            subject=org_id, 
            expires_delta=timedelta(minutes=15),
            extra_data={
                "role": "admin",
                "type": "password_reset",
                "pwf": _password_mark(org.admin_password_hash),
            }
        )

        # 3. "Send" Email
        reset_link = f"{settings.RECRUITER_URL}/admin/reset-password?token={token}"
        

        # Send Real Email
        try:
            await EmailService.send_password_reset_email(
                email=email,
                name=org.organization_name,
                reset_link=reset_link
            )
        except Exception as e:
            logger.error(f"Failed to send password reset email to {email}: {e}")

        return True

    async def reset_password(self, token: str, new_password: str) -> bool:
        """
        Reset password using a token.
        """
        # 1. Decode and verify token
        try:
            payload = decode_token(token)
            if payload.get("type") != "password_reset" or payload.get("role") != "admin":
                raise UnauthorizedException("Invalid reset token type")
            org_id_str = payload.get("sub")
            org_id = UUID(org_id_str)
        except Exception:
            raise UnauthorizedException("Invalid or expired reset token")

        # 2. Hash new password
        new_hash = hash_password(new_password)

        # 3. Update in DB
        try:
            # Verify org exists first
            res = await self.session.execute(
                select(Organization).where(Organization.id == org_id)
            )
            org = res.scalar_one_or_none()
            
            if not org:
                raise UnauthorizedException("Organization not found")
            if payload.get("pwf") != _password_mark(org.admin_password_hash):
                raise UnauthorizedException("Reset link already used")

            # Update password
            org.admin_password_hash = new_hash
            self.session.add(org)
            await self.session.commit()
            
        except UnauthorizedException:
            raise
        except Exception as e:
            logger.error(f"Error resetting password: {e}")
            await self.session.rollback()
            raise UnauthorizedException("Account service unavailable")

        return True

    async def organization_user_forgot_password(self, email: str) -> bool:
        """
        Request a password reset for organization user (HR/Technical recruiter).
        Sends an email (logged to console for now).
        """
        # 1. Fetch OrganizationUser by email
        query = select(OrganizationUser).where(OrganizationUser.email == email)
        result = await self.session.execute(query)
        user = result.scalar_one_or_none()

        if not user:
            # We return True even if email not found to prevent user enumeration
            logger.info(f"Password reset requested for non-existent organization user email: {email}")
            return True
            
        user_id = user.id

        # 2. Generate a sensitive token (short lived: 15 mins)
        token = create_access_token(
            subject=user_id, 
            expires_delta=timedelta(minutes=15),
            extra_data={
                "role": user.role,
                "type": "password_reset",
                "pwf": _password_mark(user.password_hash),
            }
        )

        # 3. "Send" Email
        reset_link = f"{settings.RECRUITER_URL}/recruiter/reset-password?token={token}"
        

        # Send Real Email
        try:
            await EmailService.send_password_reset_email(
                email=email,
                name=f"{user.first_name} {user.last_name}",
                reset_link=reset_link
            )
        except Exception as e:
            logger.error(f"Failed to send password reset email to {email}: {e}")

        return True

    async def organization_user_reset_password(self, token: str, new_password: str) -> bool:
        """
        Reset password for organization user using a token.
        """
        # 1. Decode and verify token
        try:
            payload = decode_token(token)
            if payload.get("type") != "password_reset" or payload.get("role") == "admin":
                raise UnauthorizedException("Invalid reset token type")
            user_id_str = payload.get("sub")
            user_id = UUID(user_id_str)
        except Exception:
            raise UnauthorizedException("Invalid or expired reset token")

        # 2. Hash new password
        new_hash = hash_password(new_password)

        # 3. Update in DB
        try:
            # Verify user exists first
            res = await self.session.execute(
                select(OrganizationUser).where(OrganizationUser.id == user_id)
            )
            user = res.scalar_one_or_none()
            
            if not user:
                raise UnauthorizedException("User not found")
            if payload.get("pwf") != _password_mark(user.password_hash):
                raise UnauthorizedException("Reset link already used")

            # Update password
            user.password_hash = new_hash
            self.session.add(user)
            await self.session.commit()
            
        except UnauthorizedException:
            raise
        except Exception as e:
            logger.error(f"Error resetting organization user password: {e}")
            await self.session.rollback()
            raise UnauthorizedException("Account service unavailable")

        return True

    async def change_password(self, user_id: UUID, old_password: str, new_password: str, is_admin: bool = False) -> bool:
        """
        Change password for logged-in user. Requires verification of old password.
        """
        try:
            current_hash = None
            user_obj = None
            
            if is_admin:
                # 1. Fetch Organization admin password
                res = await self.session.execute(
                    select(Organization).where(Organization.id == user_id)
                )
                user_obj = res.scalar_one_or_none()
                if user_obj:
                    current_hash = user_obj.admin_password_hash
            else:
                # 2. Fetch User password
                res = await self.session.execute(
                    select(OrganizationUser).where(OrganizationUser.id == user_id)
                )
                user_obj = res.scalar_one_or_none()
                if user_obj:
                    current_hash = user_obj.password_hash

            if not user_obj or not current_hash:
                raise UnauthorizedException("User not found")

            # 3. Verify old password
            if not verify_password(old_password, current_hash):
                raise UnauthorizedException("Incorrect old password")
            
            # 4. Hash new password
            new_hash = hash_password(new_password)
            
            # 5. Update
            if is_admin:
                user_obj.admin_password_hash = new_hash
            else:
                user_obj.password_hash = new_hash
                
            self.session.add(user_obj)
            await self.session.commit()
                
            return True
            
        except Exception as e:
            await self.session.rollback()
            if isinstance(e, UnauthorizedException):
                raise e
            print(f"Error changing password: {e}")
            raise HTTPException(status_code=500, detail="Failed to change password")

    async def login(self, email: str, password: str) -> TokenResponse:
        # TODO: Implement login
        pass

    async def refresh_tokens(self, refresh_token: str) -> TokenResponse:
        """
        Refresh tokens using a valid refresh token.
        """
        payload = decode_token(refresh_token)
        if not payload or payload.get("type") != "refresh" or not payload.get("role"):
            raise UnauthorizedException("Invalid or expired refresh token")
            
        user_id = payload.get("sub")
        if not user_id:
            raise UnauthorizedException("Invalid token payload")
            
        await self._load_account(payload)  # the account must still be usable

        # Extract metadata to preserve it in new tokens
        # Filter out JWT reserved claims
        extra_data = {k: v for k, v in payload.items() if k not in ["sub", "exp", "iat", "nbf", "jti", "type"]}
        
        new_access_token = create_access_token(subject=user_id, extra_data=extra_data)
        new_refresh_token = create_refresh_token(subject=user_id, extra_data=extra_data)
        
        return TokenResponse(
            access_token=new_access_token,
            refresh_token=new_refresh_token
        )

    '''-------------- Logout -----------------------'''

    async def logout(self, user_id: UUID, role: str) -> bool:
        """
        Record logout for org users (update last_login_at timestamp).
        Token invalidation is handled client-side.
        """
        if role != "admin":
            try:
                res = await self.session.execute(
                    select(OrganizationUser).where(OrganizationUser.id == user_id)
                )
                user = res.scalar_one_or_none()
                if user:
                    user.last_login_at = datetime.utcnow()
                    self.session.add(user)
                    await self.session.commit()
            except Exception as e:
                logger.error(f"Error recording logout for user {user_id}: {e}")
                await self.session.rollback()
        return True

    async def get_current_user(self, token: str) -> User:
        """Get current user from an access token."""
        payload = decode_token(token)
        if not payload or payload.get("type") != "access" or not payload.get("role"):
            raise UnauthorizedException("Invalid token")
        return await self._load_account(payload)

    async def _load_account(self, payload: dict) -> User:
        try:
            account_id = UUID(payload["sub"])
            if payload["role"] == "admin":
                org = await self.session.get(Organization, account_id)
                if not org or org.is_deleted:
                    raise UnauthorizedException("Organization not found")
                # a user-shaped object for the role dependencies
                return User(
                    id=org.id,
                    organization_id=org.id,
                    email=org.admin_email,
                    password_hash=org.admin_password_hash,
                    first_name=org.organization_name,
                    last_name="",
                    role="admin",
                    status="active",
                )

            result = await self.session.execute(select(User).where(User.id == account_id))
            user = result.scalar_one_or_none()
            if not user or user.is_deleted:
                raise UnauthorizedException("User not found")
            # Normalize status for check in deps.py
            if str(user.status).lower() == "active":
                user.status = "active"
            elif payload.get("type") == "refresh":
                raise UnauthorizedException("User is not active")
            return user
        except UnauthorizedException:
            raise
        except Exception as e:
            logger.error(f"Error loading account: {e}")
            raise UnauthorizedException("Invalid authentication")

    async def _get_user_by_email(self, email: str) -> User | None:
        statement = select(User).where(User.email == email)
        result = await self.session.execute(statement)
        return result.scalar_one_or_none()

    async def _get_user_by_id(self, user_id: UUID) -> User | None:
        statement = select(User).where(User.id == user_id)
        result = await self.session.execute(statement)
        return result.scalar_one_or_none()
