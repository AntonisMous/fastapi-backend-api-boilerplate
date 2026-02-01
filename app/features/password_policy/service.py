# app/features/password_policy/service.py
"""
Password policy service.
"""

import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import HTTPException, status

from app.core.security import hash_password, verify_password
from app.features.password_policy.model import PasswordHistory, PasswordPolicy as PasswordPolicyModel
from app.features.password_policy.validator import PasswordPolicy, PasswordValidator, ValidationResult
from app.features.users.model import User

logger = logging.getLogger(__name__)

# Default policy for tenants without custom policy
DEFAULT_POLICY = PasswordPolicy(
    min_length=8,
    max_length=128,
    require_uppercase=True,
    require_lowercase=True,
    require_digit=True,
    require_special=True,
    check_breached=True,
    history_count=5,
)


class PasswordPolicyService:
    """Service for password policy management."""

    @staticmethod
    async def get_policy(tenant_id: Optional[int] = None) -> PasswordPolicy:
        """
        Get the password policy for a tenant.

        Args:
            tenant_id: Optional tenant ID (uses default if None)

        Returns:
            PasswordPolicy configuration
        """
        if tenant_id:
            policy_model = await PasswordPolicyModel.get_or_none(tenant_id=tenant_id)
            if policy_model:
                return PasswordPolicy(
                    min_length=policy_model.min_length,
                    max_length=policy_model.max_length,
                    require_uppercase=policy_model.require_uppercase,
                    require_lowercase=policy_model.require_lowercase,
                    require_digit=policy_model.require_digit,
                    require_special=policy_model.require_special,
                    check_breached=policy_model.check_breached,
                    history_count=policy_model.history_count,
                )

        return DEFAULT_POLICY

    @staticmethod
    async def validate_password(
        password: str,
        tenant_id: Optional[int] = None,
        user_id: Optional[int] = None,
        check_history: bool = True,
    ) -> ValidationResult:
        """
        Validate a password against policy and history.

        Args:
            password: The password to validate
            tenant_id: Optional tenant ID for policy lookup
            user_id: Optional user ID for history check
            check_history: Whether to check password history

        Returns:
            ValidationResult
        """
        policy = await PasswordPolicyService.get_policy(tenant_id)
        validator = PasswordValidator(policy)

        result = await validator.validate(password)

        # Check password history
        if check_history and user_id and result.is_valid:
            is_reused = await PasswordPolicyService._check_password_history(
                user_id=user_id,
                password=password,
                history_count=policy.history_count,
            )
            if is_reused:
                result.is_valid = False
                result.errors.append(
                    f"Cannot reuse any of your last {policy.history_count} passwords"
                )

        return result

    @staticmethod
    async def _check_password_history(
        user_id: int,
        password: str,
        history_count: int,
    ) -> bool:
        """
        Check if password was used recently.

        Returns:
            True if password was used in recent history
        """
        if history_count <= 0:
            return False

        # Get recent password hashes
        history = await PasswordHistory.filter(
            user_id=user_id
        ).order_by("-created_at").limit(history_count)

        for entry in history:
            if verify_password(password, entry.password_hash):
                return True

        return False

    @staticmethod
    async def record_password_change(
        user_id: int,
        password_hash: str,
    ) -> None:
        """
        Record a password change in history.

        Args:
            user_id: The user ID
            password_hash: The hashed password
        """
        await PasswordHistory.create(
            user_id=user_id,
            password_hash=password_hash,
        )

        # Cleanup old history (keep last 10)
        old_entries = await PasswordHistory.filter(
            user_id=user_id
        ).order_by("-created_at").offset(10)

        for entry in old_entries:
            await entry.delete()

    @staticmethod
    async def change_password(
        user: User,
        current_password: str,
        new_password: str,
    ) -> dict:
        """
        Change a user's password with validation.

        Args:
            user: The user
            current_password: Current password for verification
            new_password: New password to set

        Returns:
            Result dict

        Raises:
            HTTPException on validation failure
        """
        # Verify current password
        if not verify_password(current_password, user.hashed_password):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Current password is incorrect",
            )

        # Check new password is different
        if current_password == new_password:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="New password must be different from current password",
            )

        # Get tenant ID
        tenant_id = None
        if user.tenant_id:
            tenant_id = user.tenant_id

        # Validate new password
        result = await PasswordPolicyService.validate_password(
            password=new_password,
            tenant_id=tenant_id,
            user_id=user.id,
            check_history=True,
        )

        if not result.is_valid:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={"errors": result.errors, "warnings": result.warnings},
            )

        # Record current password in history before changing
        await PasswordPolicyService.record_password_change(
            user_id=user.id,
            password_hash=user.hashed_password,
        )

        # Update password
        user.hashed_password = hash_password(new_password)
        await user.save()

        logger.info(f"Password changed for user {user.id}")

        return {
            "message": "Password changed successfully",
            "warnings": result.warnings,
        }

    @staticmethod
    async def check_password_expiry(user: User) -> dict:
        """
        Check if user's password is expired or expiring soon.

        Args:
            user: The user to check

        Returns:
            Dict with expiry status
        """
        tenant_id = user.tenant_id if user.tenant_id else None
        policy_model = None

        if tenant_id:
            policy_model = await PasswordPolicyModel.get_or_none(tenant_id=tenant_id)

        if not policy_model or policy_model.max_age_days <= 0:
            return {
                "expires": False,
                "expired": False,
                "days_until_expiry": None,
            }

        # Get last password change
        last_change = await PasswordHistory.filter(
            user_id=user.id
        ).order_by("-created_at").first()

        if not last_change:
            # No history = password set at account creation
            password_age = datetime.now(timezone.utc) - user.created_at
        else:
            password_age = datetime.now(timezone.utc) - last_change.created_at

        days_since_change = password_age.days
        days_until_expiry = policy_model.max_age_days - days_since_change

        return {
            "expires": True,
            "expired": days_until_expiry <= 0,
            "days_until_expiry": max(0, days_until_expiry),
            "warning": days_until_expiry <= policy_model.warning_days and days_until_expiry > 0,
        }

    @staticmethod
    async def set_tenant_policy(
        tenant_id: int,
        **policy_settings,
    ) -> PasswordPolicyModel:
        """
        Set or update password policy for a tenant.

        Args:
            tenant_id: The tenant ID
            **policy_settings: Policy configuration

        Returns:
            Updated policy model
        """
        policy, created = await PasswordPolicyModel.get_or_create(
            tenant_id=tenant_id,
            defaults=policy_settings,
        )

        if not created:
            for key, value in policy_settings.items():
                if hasattr(policy, key):
                    setattr(policy, key, value)
            await policy.save()

        return policy

    @staticmethod
    async def get_policy_info(tenant_id: Optional[int] = None) -> dict:
        """Get password policy requirements in human-readable format."""
        policy = await PasswordPolicyService.get_policy(tenant_id)

        requirements = []

        requirements.append(f"Minimum {policy.min_length} characters")

        if policy.require_uppercase:
            requirements.append("At least one uppercase letter")

        if policy.require_lowercase:
            requirements.append("At least one lowercase letter")

        if policy.require_digit:
            requirements.append("At least one number")

        if policy.require_special:
            requirements.append("At least one special character (!@#$%^&*...)")

        if policy.check_breached:
            requirements.append("Must not appear in known data breaches")

        if policy.history_count > 0:
            requirements.append(f"Cannot reuse last {policy.history_count} passwords")

        return {
            "requirements": requirements,
            "min_length": policy.min_length,
            "max_length": policy.max_length,
        }
