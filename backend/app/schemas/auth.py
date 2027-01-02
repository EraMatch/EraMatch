from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field, field_validator


class LoginRequest(BaseModel):
    """Login request body."""
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    """Token response."""
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class TokenPayload(BaseModel):
    """JWT token payload."""
    sub: str
    exp: int
    type: str


class RefreshRequest(BaseModel):
    """Refresh token request."""
    refresh_token: str


class UserResponse(BaseModel):
    """User info response (for recruiters/org users)."""
    id: UUID
    email: str
    first_name: str
    last_name: str
    role: str
    organization_id: UUID
    created_at: datetime | None = None
    phone_number: str | None = None
    status: str | None = "active"
    
    class Config:
        from_attributes = True


class AdminLoginResponseUser(BaseModel):
    """Admin user info in login response."""
    user_id: UUID
    organization_id: UUID
    full_name: str
    role: str = "admin"


class AdminLoginResponse(BaseModel):
    """Admin login response."""
    success: bool
    access_token: str
    token: str | None = None  # Frontend compatibility
    refresh_token: str
    token_type: str = "bearer"
    user: AdminLoginResponseUser


class ForgotPasswordRequest(BaseModel):
    """Forgot password request body."""
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    """Reset password request body."""
    token: str
    password: str


class CandidateResetRequest(BaseModel):
    """Set a new candidate password with the link from the email."""
    token: str
    password: str = Field(min_length=8)

    @field_validator("password")
    @classmethod
    def fits_bcrypt(cls, value: str) -> str:
        if len(value.encode()) > 72:
            raise ValueError("The password is too long.")
        return value


class CandidateLoginRequest(BaseModel):
    """Candidate login request body."""
    username: str
    password: str


class CandidateAuthResponse(BaseModel):
    """Candidate profile response after authentication."""
    candidate_id: UUID
    email: str
    username: str | None = None
    full_name: str
    phone: str | None
    location: str | None
    linkedin_url: str | None
    github_url: str | None
    portfolio_url: str | None
    avatar_url: str | None
    organization_id: UUID
    
    class Config:
        from_attributes = True


class LogoutResponse(BaseModel):
    """Logout response."""
    success: bool
    message: str = "Logged out successfully"
