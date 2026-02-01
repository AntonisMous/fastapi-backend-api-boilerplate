# app/features/api_keys/model.py
"""
API Key model for machine-to-machine authentication.
"""

import secrets
from datetime import datetime
from enum import Enum
from typing import Optional

from tortoise import fields
from tortoise.models import Model


class APIKeyScope(str, Enum):
    """Scopes/permissions for API keys."""
    READ = "read"
    WRITE = "write"
    DELETE = "delete"
    ADMIN = "admin"
    TASKS = "tasks"
    WEBHOOKS = "webhooks"


class APIKey(Model):
    """
    Model for API keys.

    API keys provide authentication for external integrations
    and machine-to-machine communication.
    """
    id = fields.IntField(pk=True)

    # Key identification
    name = fields.CharField(max_length=100)
    key_prefix = fields.CharField(max_length=8, index=True)  # First 8 chars for lookup
    key_hash = fields.CharField(max_length=255)  # Hashed full key
    description = fields.TextField(null=True)

    # Ownership
    tenant = fields.ForeignKeyField(
        "models.Tenant",
        related_name="api_keys",
        on_delete=fields.CASCADE,
    )
    created_by = fields.ForeignKeyField(
        "models.User",
        related_name="created_api_keys",
        null=True,
        on_delete=fields.SET_NULL,
    )

    # Permissions
    scopes = fields.JSONField(default=list)  # List of APIKeyScope values

    # Status
    is_active = fields.BooleanField(default=True, index=True)
    expires_at = fields.DatetimeField(null=True, index=True)

    # Usage tracking
    last_used_at = fields.DatetimeField(null=True)
    last_used_ip = fields.CharField(max_length=45, null=True)
    usage_count = fields.IntField(default=0)

    # Rate limiting
    rate_limit_per_minute = fields.IntField(null=True)  # None = no limit
    rate_limit_per_day = fields.IntField(null=True)

    # Metadata
    created_at = fields.DatetimeField(auto_now_add=True)
    updated_at = fields.DatetimeField(auto_now=True)
    metadata = fields.JSONField(null=True)

    class Meta:
        table = "api_keys"
        unique_together = (("tenant", "name"),)

    def __str__(self):
        return f"APIKey({self.name})"

    @classmethod
    def generate_key(cls) -> tuple:
        """
        Generate a new API key.

        Returns:
            Tuple of (full_key, key_prefix, key_hash)
        """
        from passlib.hash import bcrypt

        # Generate a secure random key
        # Format: sk_live_xxxxxxxx (similar to Stripe)
        key = f"sk_live_{secrets.token_urlsafe(32)}"
        prefix = key[:8]
        key_hash = bcrypt.hash(key)

        return key, prefix, key_hash

    @classmethod
    def verify_key(cls, plain_key: str, hashed_key: str) -> bool:
        """Verify an API key against its hash."""
        from passlib.hash import bcrypt
        return bcrypt.verify(plain_key, hashed_key)

    def is_expired(self) -> bool:
        """Check if the API key has expired."""
        if self.expires_at is None:
            return False
        return datetime.utcnow() > self.expires_at

    def is_valid(self) -> bool:
        """Check if the API key is valid for use."""
        return self.is_active and not self.is_expired()

    def has_scope(self, scope: APIKeyScope) -> bool:
        """Check if the API key has a specific scope."""
        if APIKeyScope.ADMIN.value in self.scopes:
            return True
        return scope.value in self.scopes

    async def record_usage(self, ip_address: Optional[str] = None) -> None:
        """Record API key usage."""
        self.last_used_at = datetime.utcnow()
        self.last_used_ip = ip_address
        self.usage_count += 1
        await self.save(update_fields=["last_used_at", "last_used_ip", "usage_count"])
