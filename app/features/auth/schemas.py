# app/features/auth/schemas.py

from typing import Optional
from pydantic import BaseModel, EmailStr, Field


class LoginRequest(BaseModel):
    email: EmailStr = Field(..., example="user@example.com")
    password: str = Field(..., min_length=8, max_length=128, example="StrongP@ss123")


class RegisterRequest(BaseModel):
    email: EmailStr = Field(..., example="user@example.com")
    password: str = Field(..., min_length=8, max_length=128, example="StrongP@ss123")
    tenant_name: Optional[str] = Field(None, min_length=1, max_length=100, example="My Company")


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class TokenPayload(BaseModel):
    sub: str  # User ID
    exp: int  # Expiration timestamp
    type: str  # Token type: 'access' or 'refresh'


class RefreshTokenRequest(BaseModel):
    refresh_token: str


class LoginResponse(BaseModel):
    """Response from login - may require MFA verification."""
    access_token: Optional[str] = None
    refresh_token: Optional[str] = None
    token_type: str = "bearer"
    mfa_required: bool = False
    mfa_token: Optional[str] = None  # Temporary token for MFA verification


class MFAVerifyRequest(BaseModel):
    """Request to complete MFA verification."""
    mfa_token: str = Field(..., description="Temporary MFA token from login")
    code: str = Field(..., min_length=6, max_length=16, description="TOTP or backup code")
