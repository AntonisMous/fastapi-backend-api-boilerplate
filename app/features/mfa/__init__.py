# app/features/mfa/__init__.py
"""
Multi-Factor Authentication (MFA/2FA) feature.

Supports TOTP-based authentication with backup codes.
"""

from app.features.mfa.model import UserMFA, MFABackupCode
from app.features.mfa.service import MFAService

__all__ = [
    "UserMFA",
    "MFABackupCode",
    "MFAService",
]
