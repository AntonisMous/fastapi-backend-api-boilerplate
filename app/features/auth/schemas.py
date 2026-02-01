# app/features/auth/schemas.py

from pydantic import BaseModel, EmailStr, Field


class LoginRequest(BaseModel):
    email: EmailStr = Field(..., example="user@example.com")
    password: str = Field(..., min_length=8, max_length=128, example="StrongP@ss123")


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
