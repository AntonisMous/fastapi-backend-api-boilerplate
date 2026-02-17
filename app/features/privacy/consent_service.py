# app/features/privacy/consent_service.py
"""
Consent management service.

Handles tracking and management of user consent for GDPR compliance.
"""

import logging
from datetime import datetime, timezone
from typing import Optional

from app.features.privacy.model import (
    ConsentAuditLog,
    ConsentType,
    UserConsent,
)

logger = logging.getLogger(__name__)


class ConsentService:
    """
    Service for managing user consent.

    Provides methods to:
    - Grant/revoke consent
    - Check consent status
    - Get consent history
    - Bulk consent operations
    """

    # Default policy versions (should be configurable)
    CURRENT_POLICY_VERSIONS = {
        ConsentType.TERMS_OF_SERVICE: "1.0",
        ConsentType.PRIVACY_POLICY: "1.0",
        ConsentType.MARKETING_EMAIL: "1.0",
        ConsentType.MARKETING_SMS: "1.0",
        ConsentType.ANALYTICS: "1.0",
        ConsentType.THIRD_PARTY_SHARING: "1.0",
        ConsentType.PROFILING: "1.0",
        ConsentType.COOKIES_ESSENTIAL: "1.0",
        ConsentType.COOKIES_FUNCTIONAL: "1.0",
        ConsentType.COOKIES_ANALYTICS: "1.0",
        ConsentType.COOKIES_MARKETING: "1.0",
    }

    # Required consents (cannot use service without these)
    REQUIRED_CONSENTS = {
        ConsentType.TERMS_OF_SERVICE,
        ConsentType.PRIVACY_POLICY,
        ConsentType.COOKIES_ESSENTIAL,
    }

    @classmethod
    async def grant_consent(
        cls,
        user_id: int,
        consent_type: ConsentType,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
        source: Optional[str] = None,
        policy_version: Optional[str] = None,
    ) -> UserConsent:
        """
        Grant consent for a specific purpose.

        Args:
            user_id: User ID
            consent_type: Type of consent
            ip_address: Client IP address
            user_agent: Client user agent
            source: Source of consent (web, mobile, api)
            policy_version: Version of policy being consented to

        Returns:
            UserConsent record
        """
        version = policy_version or cls.CURRENT_POLICY_VERSIONS.get(consent_type)
        now = datetime.now(timezone.utc)

        # Get or create consent record
        consent, created = await UserConsent.get_or_create(
            user_id=user_id,
            consent_type=consent_type,
            defaults={
                "granted": True,
                "policy_version": version,
                "ip_address": ip_address,
                "user_agent": user_agent[:500] if user_agent else None,
                "granted_at": now,
            },
        )

        previous_value = None if created else consent.granted

        if not created:
            # Update existing consent
            consent.granted = True
            consent.policy_version = version
            consent.ip_address = ip_address
            consent.user_agent = user_agent[:500] if user_agent else None
            consent.granted_at = now
            consent.revoked_at = None
            await consent.save()

        # Create audit log
        await ConsentAuditLog.create(
            user_id=user_id,
            consent_type=consent_type,
            action="granted" if created or not previous_value else "updated",
            previous_value=previous_value,
            new_value=True,
            policy_version=version,
            ip_address=ip_address,
            user_agent=user_agent[:500] if user_agent else None,
            source=source,
        )

        logger.info(
            f"Consent granted: user={user_id}, type={consent_type.value}, "
            f"version={version}"
        )

        return consent

    @classmethod
    async def revoke_consent(
        cls,
        user_id: int,
        consent_type: ConsentType,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
        source: Optional[str] = None,
    ) -> Optional[UserConsent]:
        """
        Revoke consent for a specific purpose.

        Args:
            user_id: User ID
            consent_type: Type of consent to revoke

        Returns:
            Updated UserConsent or None if not found

        Raises:
            ValueError if trying to revoke required consent
        """
        if consent_type in cls.REQUIRED_CONSENTS:
            raise ValueError(
                f"Cannot revoke required consent: {consent_type.value}. "
                "To revoke, user must delete their account."
            )

        consent = await UserConsent.get_or_none(
            user_id=user_id,
            consent_type=consent_type,
        )

        if not consent:
            return None

        previous_value = consent.granted
        now = datetime.now(timezone.utc)

        consent.granted = False
        consent.revoked_at = now
        await consent.save()

        # Create audit log
        await ConsentAuditLog.create(
            user_id=user_id,
            consent_type=consent_type,
            action="revoked",
            previous_value=previous_value,
            new_value=False,
            policy_version=consent.policy_version,
            ip_address=ip_address,
            user_agent=user_agent[:500] if user_agent else None,
            source=source,
        )

        logger.info(f"Consent revoked: user={user_id}, type={consent_type.value}")

        return consent

    @classmethod
    async def check_consent(
        cls,
        user_id: int,
        consent_type: ConsentType,
    ) -> bool:
        """
        Check if user has granted consent for a specific purpose.

        Args:
            user_id: User ID
            consent_type: Type of consent to check

        Returns:
            True if consent is granted, False otherwise
        """
        consent = await UserConsent.get_or_none(
            user_id=user_id,
            consent_type=consent_type,
        )

        return consent.granted if consent else False

    @classmethod
    async def check_multiple_consents(
        cls,
        user_id: int,
        consent_types: list[ConsentType],
    ) -> dict[ConsentType, bool]:
        """
        Check multiple consent types at once.

        Args:
            user_id: User ID
            consent_types: List of consent types to check

        Returns:
            Dict mapping consent type to granted status
        """
        consents = await UserConsent.filter(
            user_id=user_id,
            consent_type__in=consent_types,
        )

        result = {ct: False for ct in consent_types}
        for consent in consents:
            result[consent.consent_type] = consent.granted

        return result

    @classmethod
    async def get_all_consents(
        cls,
        user_id: int,
    ) -> dict[ConsentType, dict]:
        """
        Get all consent statuses for a user.

        Returns:
            Dict with consent type as key and details as value
        """
        consents = await UserConsent.filter(user_id=user_id)

        result = {}
        for consent in consents:
            result[consent.consent_type] = {
                "granted": consent.granted,
                "policy_version": consent.policy_version,
                "granted_at": consent.granted_at.isoformat() if consent.granted_at else None,
                "revoked_at": consent.revoked_at.isoformat() if consent.revoked_at else None,
            }

        # Add missing consent types as not granted
        for consent_type in ConsentType:
            if consent_type not in result:
                result[consent_type] = {
                    "granted": False,
                    "policy_version": None,
                    "granted_at": None,
                    "revoked_at": None,
                }

        return result

    @classmethod
    async def bulk_update_consents(
        cls,
        user_id: int,
        consents: dict[ConsentType, bool],
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
        source: Optional[str] = None,
    ) -> dict[ConsentType, UserConsent]:
        """
        Update multiple consents at once.

        Args:
            user_id: User ID
            consents: Dict mapping consent type to desired state
            ip_address: Client IP
            user_agent: Client user agent
            source: Source of consent change

        Returns:
            Dict of updated UserConsent records
        """
        result = {}

        for consent_type, granted in consents.items():
            if granted:
                consent = await cls.grant_consent(
                    user_id=user_id,
                    consent_type=consent_type,
                    ip_address=ip_address,
                    user_agent=user_agent,
                    source=source,
                )
            else:
                consent = await cls.revoke_consent(
                    user_id=user_id,
                    consent_type=consent_type,
                    ip_address=ip_address,
                    user_agent=user_agent,
                    source=source,
                )

            if consent:
                result[consent_type] = consent

        return result

    @classmethod
    async def get_consent_history(
        cls,
        user_id: int,
        consent_type: Optional[ConsentType] = None,
        limit: int = 50,
    ) -> list[ConsentAuditLog]:
        """
        Get consent change history for a user.

        Args:
            user_id: User ID
            consent_type: Optional filter by consent type
            limit: Maximum records to return

        Returns:
            List of ConsentAuditLog records
        """
        query = ConsentAuditLog.filter(user_id=user_id)

        if consent_type:
            query = query.filter(consent_type=consent_type)

        return await query.order_by("-created_at").limit(limit)

    @classmethod
    async def has_required_consents(cls, user_id: int) -> tuple[bool, list[ConsentType]]:
        """
        Check if user has all required consents.

        Returns:
            Tuple of (has_all_required, missing_consents)
        """
        consents = await cls.check_multiple_consents(
            user_id=user_id,
            consent_types=list(cls.REQUIRED_CONSENTS),
        )

        missing = [ct for ct, granted in consents.items() if not granted]

        return len(missing) == 0, missing

    @classmethod
    async def needs_consent_renewal(
        cls,
        user_id: int,
        consent_type: ConsentType,
    ) -> bool:
        """
        Check if consent needs renewal due to policy update.

        Returns:
            True if current policy version differs from consented version
        """
        consent = await UserConsent.get_or_none(
            user_id=user_id,
            consent_type=consent_type,
        )

        if not consent or not consent.granted:
            return True

        current_version = cls.CURRENT_POLICY_VERSIONS.get(consent_type)

        return consent.policy_version != current_version
