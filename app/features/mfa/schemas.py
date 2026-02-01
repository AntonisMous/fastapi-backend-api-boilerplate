# app/features/mfa/schemas.py
"""
MFA/2FA schemas.
"""

from typing import Optional

from pydantic import BaseModel, Field


class MFAStatusResponse(BaseModel):
    """MFA status for a user."""
    enabled: bool
    method: Optional[str] = None
    has_backup_codes: bool
    backup_codes_remaining: Optional[int] = None
    enabled_at: Optional[str] = None
    last_used_at: Optional[str] = None


class MFASetupResponse(BaseModel):
    """Response from TOTP setup."""
    secret: str = Field(..., description="Base32-encoded secret for manual entry")
    provisioning_uri: str = Field(..., description="URI for authenticator apps")
    qr_code: str = Field(..., description="Base64-encoded QR code image")
    message: str


class VerifyCodeRequest(BaseModel):
    """Request to verify a TOTP code."""
    code: str = Field(..., min_length=6, max_length=8, description="6-digit TOTP code")


class MFAEnableResponse(BaseModel):
    """Response after enabling MFA."""
    message: str
    backup_codes: list[str] = Field(..., description="One-time backup codes")
    warning: str


class DisableMFARequest(BaseModel):
    """Request to disable MFA."""
    code: str = Field(..., min_length=6, max_length=16, description="TOTP or backup code")


class RegenerateCodesRequest(BaseModel):
    """Request to regenerate backup codes."""
    code: str = Field(..., min_length=6, max_length=8, description="Current TOTP code")


class BackupCodesResponse(BaseModel):
    """Response with new backup codes."""
    backup_codes: list[str]
    warning: str


class MFALoginRequest(BaseModel):
    """Request for MFA verification during login."""
    user_id: int = Field(..., description="User ID from initial login")
    code: str = Field(..., min_length=6, max_length=16, description="TOTP or backup code")
