# app/features/api_keys/repository.py
"""
Repository for API key data access.
"""

from datetime import datetime
from typing import List, Optional

from app.features.api_keys.model import APIKey, APIKeyScope
from app.features.tenants.model import Tenant
from app.features.users.model import User


class APIKeyRepository:
    """Repository for APIKey data access."""

    @staticmethod
    async def create(
        name: str,
        tenant: Tenant,
        created_by: User,
        scopes: List[APIKeyScope],
        description: Optional[str] = None,
        expires_at: Optional[datetime] = None,
        rate_limit_per_minute: Optional[int] = None,
        rate_limit_per_day: Optional[int] = None,
        metadata: Optional[dict] = None,
    ) -> tuple:
        """
        Create a new API key.

        Returns:
            Tuple of (APIKey, plain_key)
            Note: The plain key is only returned once and cannot be retrieved later.
        """
        # Generate the key
        plain_key, prefix, key_hash = APIKey.generate_key()

        # Create the API key record
        api_key = await APIKey.create(
            name=name,
            key_prefix=prefix,
            key_hash=key_hash,
            tenant=tenant,
            created_by=created_by,
            scopes=[s.value for s in scopes],
            description=description,
            expires_at=expires_at,
            rate_limit_per_minute=rate_limit_per_minute,
            rate_limit_per_day=rate_limit_per_day,
            metadata=metadata,
        )

        return api_key, plain_key

    @staticmethod
    async def get_by_id(key_id: int) -> Optional[APIKey]:
        """Get API key by ID."""
        return await APIKey.get_or_none(id=key_id).prefetch_related("tenant")

    @staticmethod
    async def get_by_prefix(prefix: str) -> Optional[APIKey]:
        """Get API key by prefix."""
        return await APIKey.get_or_none(
            key_prefix=prefix,
            is_active=True,
        ).prefetch_related("tenant")

    @staticmethod
    async def validate_key(plain_key: str) -> Optional[APIKey]:
        """
        Validate an API key and return the corresponding record.

        Args:
            plain_key: The full plain text API key

        Returns:
            APIKey if valid, None otherwise
        """
        if not plain_key or len(plain_key) < 8:
            return None

        prefix = plain_key[:8]
        api_key = await APIKeyRepository.get_by_prefix(prefix)

        if not api_key:
            return None

        # Verify the full key
        if not APIKey.verify_key(plain_key, api_key.key_hash):
            return None

        # Check if valid
        if not api_key.is_valid():
            return None

        return api_key

    @staticmethod
    async def list_by_tenant(tenant: Tenant) -> List[APIKey]:
        """List all API keys for a tenant."""
        return await APIKey.filter(
            tenant=tenant,
        ).order_by("-created_at").all()

    @staticmethod
    async def list_active_by_tenant(tenant: Tenant) -> List[APIKey]:
        """List active API keys for a tenant."""
        return await APIKey.filter(
            tenant=tenant,
            is_active=True,
        ).order_by("-created_at").all()

    @staticmethod
    async def deactivate(api_key: APIKey) -> APIKey:
        """Deactivate an API key."""
        api_key.is_active = False
        await api_key.save(update_fields=["is_active", "updated_at"])
        return api_key

    @staticmethod
    async def update_scopes(
        api_key: APIKey,
        scopes: List[APIKeyScope],
    ) -> APIKey:
        """Update API key scopes."""
        api_key.scopes = [s.value for s in scopes]
        await api_key.save(update_fields=["scopes", "updated_at"])
        return api_key

    @staticmethod
    async def delete(api_key: APIKey) -> None:
        """Permanently delete an API key."""
        await api_key.delete()

    @staticmethod
    async def cleanup_expired() -> int:
        """Deactivate expired API keys."""
        now = datetime.utcnow()
        updated = await APIKey.filter(
            expires_at__lt=now,
            is_active=True,
        ).update(is_active=False)
        return updated
