# app/features/mfa/model.py
"""
Multi-Factor Authentication models.
"""

from enum import Enum

from tortoise import fields
from tortoise.models import Model


class MFAMethod(str, Enum):
    """Supported MFA methods."""
    TOTP = "totp"  # Time-based One-Time Password (e.g., Google Authenticator)
    # Future: SMS = "sms", EMAIL = "email", WEBAUTHN = "webauthn"


class UserMFA(Model):
    """
    Stores MFA configuration for a user.

    Each user can have MFA enabled with a TOTP secret.
    The secret is encrypted at rest in production.
    """
    id = fields.IntField(pk=True)

    # Link to user (one-to-one relationship)
    user = fields.OneToOneField("models.User", related_name="mfa", on_delete=fields.CASCADE)

    # MFA method and status
    method = fields.CharEnumField(MFAMethod, max_length=20, default=MFAMethod.TOTP)
    is_enabled = fields.BooleanField(default=False)

    # TOTP secret (base32 encoded, should be encrypted in production)
    secret = fields.CharField(max_length=64)

    # Provisioning info (for setup)
    provisioning_uri = fields.CharField(max_length=500, null=True)

    # Recovery
    recovery_codes_generated = fields.BooleanField(default=False)

    # Tracking
    last_used_at = fields.DatetimeField(null=True)
    enabled_at = fields.DatetimeField(null=True)

    created_at = fields.DatetimeField(auto_now_add=True)
    updated_at = fields.DatetimeField(auto_now=True)

    class Meta:
        table = "user_mfa"

    def __str__(self):
        return f"MFA({self.user_id}:{self.method})"


class MFABackupCode(Model):
    """
    Backup codes for MFA recovery.

    Each user gets a set of one-time use backup codes.
    Codes are hashed before storage.
    """
    id = fields.IntField(pk=True)

    # Link to user's MFA config
    user_mfa = fields.ForeignKeyField("models.UserMFA", related_name="backup_codes", on_delete=fields.CASCADE)

    # Hashed backup code
    code_hash = fields.CharField(max_length=128)

    # Whether this code has been used
    is_used = fields.BooleanField(default=False)
    used_at = fields.DatetimeField(null=True)

    created_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "mfa_backup_codes"

    def __str__(self):
        return f"BackupCode({self.id})"
