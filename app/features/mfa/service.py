# app/features/mfa/service.py
"""
Multi-Factor Authentication service.

Handles TOTP setup, verification, and backup code management.
"""

import base64
import hashlib
import io
import logging
import secrets
from datetime import datetime, timezone
from typing import Optional

import pyotp
import qrcode
from fastapi import HTTPException, status

from app.core.config import get_settings
from app.features.mfa.model import MFABackupCode, MFAMethod, UserMFA
from app.features.users.model import User

logger = logging.getLogger(__name__)

# Number of backup codes to generate
NUM_BACKUP_CODES = 10

# TOTP window (allow codes from adjacent time periods)
TOTP_VALID_WINDOW = 1


class MFAService:
    """Service for managing Multi-Factor Authentication."""

    @staticmethod
    async def get_mfa_status(user_id: int) -> dict:
        """Get MFA status for a user."""
        mfa = await UserMFA.get_or_none(user_id=user_id)

        if not mfa:
            return {
                "enabled": False,
                "method": None,
                "has_backup_codes": False,
            }

        backup_codes_count = await MFABackupCode.filter(
            user_mfa_id=mfa.id,
            is_used=False,
        ).count()

        return {
            "enabled": mfa.is_enabled,
            "method": mfa.method.value if mfa.is_enabled else None,
            "has_backup_codes": backup_codes_count > 0,
            "backup_codes_remaining": backup_codes_count,
            "enabled_at": mfa.enabled_at.isoformat() if mfa.enabled_at else None,
            "last_used_at": mfa.last_used_at.isoformat() if mfa.last_used_at else None,
        }

    @staticmethod
    async def setup_totp(user: User) -> dict:
        """
        Initialize TOTP setup for a user.

        Returns the secret, provisioning URI, and QR code.
        User must verify a code before MFA is enabled.
        """
        settings = get_settings()

        # Check if MFA already enabled
        existing_mfa = await UserMFA.get_or_none(user_id=user.id)
        if existing_mfa and existing_mfa.is_enabled:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="MFA is already enabled. Disable it first to set up again.",
            )

        # Generate new secret
        secret = pyotp.random_base32()

        # Create provisioning URI
        totp = pyotp.TOTP(secret)
        provisioning_uri = totp.provisioning_uri(
            name=user.email,
            issuer_name=settings.app_name,
        )

        # Generate QR code
        qr = qrcode.QRCode(
            version=1,
            error_correction=qrcode.constants.ERROR_CORRECT_L,
            box_size=10,
            border=4,
        )
        qr.add_data(provisioning_uri)
        qr.make(fit=True)

        img = qr.make_image(fill_color="black", back_color="white")

        # Convert to base64
        buffer = io.BytesIO()
        img.save(buffer, format="PNG")
        qr_base64 = base64.b64encode(buffer.getvalue()).decode()

        # Store or update MFA record (not enabled yet)
        if existing_mfa:
            existing_mfa.secret = secret
            existing_mfa.provisioning_uri = provisioning_uri
            existing_mfa.is_enabled = False
            existing_mfa.recovery_codes_generated = False
            await existing_mfa.save()
            mfa = existing_mfa
        else:
            mfa = await UserMFA.create(
                user_id=user.id,
                method=MFAMethod.TOTP,
                secret=secret,
                provisioning_uri=provisioning_uri,
                is_enabled=False,
            )

        logger.info(f"TOTP setup initiated for user {user.email}")

        return {
            "secret": secret,
            "provisioning_uri": provisioning_uri,
            "qr_code": f"data:image/png;base64,{qr_base64}",
            "message": "Scan the QR code with your authenticator app, then verify with a code.",
        }

    @staticmethod
    async def verify_and_enable(user_id: int, code: str) -> dict:
        """
        Verify TOTP code and enable MFA.

        This is called during initial setup to confirm the user
        has correctly configured their authenticator app.
        """
        mfa = await UserMFA.get_or_none(user_id=user_id)

        if not mfa or not mfa.secret:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="MFA setup not initiated. Call setup endpoint first.",
            )

        if mfa.is_enabled:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="MFA is already enabled.",
            )

        # Verify the code
        totp = pyotp.TOTP(mfa.secret)
        if not totp.verify(code, valid_window=TOTP_VALID_WINDOW):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid verification code.",
            )

        # Enable MFA
        mfa.is_enabled = True
        mfa.enabled_at = datetime.now(timezone.utc)
        await mfa.save()

        # Generate backup codes
        backup_codes = await MFAService._generate_backup_codes(mfa)

        logger.info(f"MFA enabled for user {user_id}")

        return {
            "message": "MFA enabled successfully.",
            "backup_codes": backup_codes,
            "warning": "Store these backup codes safely. They will not be shown again.",
        }

    @staticmethod
    async def verify_code(user_id: int, code: str) -> bool:
        """
        Verify a TOTP code for login.

        Also accepts backup codes.
        """
        mfa = await UserMFA.get_or_none(user_id=user_id)

        if not mfa or not mfa.is_enabled:
            # MFA not enabled, nothing to verify
            return True

        # Try TOTP first
        totp = pyotp.TOTP(mfa.secret)
        if totp.verify(code, valid_window=TOTP_VALID_WINDOW):
            mfa.last_used_at = datetime.now(timezone.utc)
            await mfa.save()
            return True

        # Try backup code
        code_hash = MFAService._hash_backup_code(code)
        backup = await MFABackupCode.get_or_none(
            user_mfa_id=mfa.id,
            code_hash=code_hash,
            is_used=False,
        )

        if backup:
            # Mark backup code as used
            backup.is_used = True
            backup.used_at = datetime.now(timezone.utc)
            await backup.save()

            mfa.last_used_at = datetime.now(timezone.utc)
            await mfa.save()

            logger.info(f"Backup code used for user {user_id}")
            return True

        return False

    @staticmethod
    async def disable_mfa(user_id: int, code: str) -> dict:
        """
        Disable MFA for a user.

        Requires valid TOTP code or backup code.
        """
        mfa = await UserMFA.get_or_none(user_id=user_id)

        if not mfa or not mfa.is_enabled:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="MFA is not enabled.",
            )

        # Verify the code first
        if not await MFAService.verify_code(user_id, code):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid verification code.",
            )

        # Delete backup codes
        await MFABackupCode.filter(user_mfa_id=mfa.id).delete()

        # Delete MFA record
        await mfa.delete()

        logger.info(f"MFA disabled for user {user_id}")

        return {
            "message": "MFA has been disabled.",
        }

    @staticmethod
    async def regenerate_backup_codes(user_id: int, code: str) -> dict:
        """
        Generate new backup codes.

        Invalidates all existing backup codes.
        Requires valid TOTP code.
        """
        mfa = await UserMFA.get_or_none(user_id=user_id)

        if not mfa or not mfa.is_enabled:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="MFA is not enabled.",
            )

        # Verify TOTP code (not backup code for this operation)
        totp = pyotp.TOTP(mfa.secret)
        if not totp.verify(code, valid_window=TOTP_VALID_WINDOW):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid verification code.",
            )

        # Delete existing backup codes
        await MFABackupCode.filter(user_mfa_id=mfa.id).delete()

        # Generate new codes
        backup_codes = await MFAService._generate_backup_codes(mfa)

        logger.info(f"Backup codes regenerated for user {user_id}")

        return {
            "backup_codes": backup_codes,
            "warning": "Store these backup codes safely. They will not be shown again.",
        }

    @staticmethod
    async def _generate_backup_codes(mfa: UserMFA) -> list[str]:
        """Generate and store backup codes."""
        codes = []

        for _ in range(NUM_BACKUP_CODES):
            # Generate readable backup code (e.g., "XXXX-XXXX")
            code = f"{secrets.token_hex(4).upper()}-{secrets.token_hex(4).upper()}"
            codes.append(code)

            # Store hashed code
            code_hash = MFAService._hash_backup_code(code)
            await MFABackupCode.create(
                user_mfa_id=mfa.id,
                code_hash=code_hash,
            )

        mfa.recovery_codes_generated = True
        await mfa.save()

        return codes

    @staticmethod
    def _hash_backup_code(code: str) -> str:
        """Hash a backup code for secure storage."""
        # Normalize: uppercase and remove dashes
        normalized = code.upper().replace("-", "")
        return hashlib.sha256(normalized.encode()).hexdigest()

    @staticmethod
    async def is_mfa_required(user_id: int) -> bool:
        """Check if MFA verification is required for a user."""
        mfa = await UserMFA.get_or_none(user_id=user_id)
        return mfa is not None and mfa.is_enabled
