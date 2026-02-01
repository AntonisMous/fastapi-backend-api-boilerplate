# app/features/feature_flags/model.py
"""
Feature flag model for dynamic feature toggling.
"""

from enum import Enum
from typing import Optional

from tortoise import fields
from tortoise.models import Model


class FeatureFlagType(str, Enum):
    """Types of feature flags."""
    BOOLEAN = "boolean"      # Simple on/off
    PERCENTAGE = "percentage"  # Gradual rollout
    USER_LIST = "user_list"  # Specific users
    TENANT_LIST = "tenant_list"  # Specific tenants


class FeatureFlag(Model):
    """
    Model for feature flags.

    Supports:
    - Global flags (all tenants)
    - Tenant-specific flags
    - User-specific flags
    - Percentage-based rollouts
    """
    id = fields.IntField(pk=True)

    # Identification
    key = fields.CharField(max_length=100, unique=True, index=True)
    name = fields.CharField(max_length=200)
    description = fields.TextField(null=True)

    # Flag type and value
    flag_type = fields.CharEnumField(FeatureFlagType, default=FeatureFlagType.BOOLEAN)
    is_enabled = fields.BooleanField(default=False, index=True)
    percentage = fields.IntField(default=0)  # 0-100 for gradual rollout

    # Targeting
    enabled_tenants = fields.JSONField(default=list)  # List of tenant IDs
    enabled_users = fields.JSONField(default=list)  # List of user IDs
    disabled_tenants = fields.JSONField(default=list)  # Explicitly disabled
    disabled_users = fields.JSONField(default=list)  # Explicitly disabled

    # Metadata
    created_at = fields.DatetimeField(auto_now_add=True)
    updated_at = fields.DatetimeField(auto_now=True)
    created_by_email = fields.CharField(max_length=255, null=True)
    metadata = fields.JSONField(null=True)

    class Meta:
        table = "feature_flags"

    def __str__(self):
        return f"FeatureFlag({self.key}: {self.is_enabled})"

    def is_enabled_for_tenant(self, tenant_id: int) -> bool:
        """Check if flag is enabled for a specific tenant."""
        # Check explicit disable
        if tenant_id in self.disabled_tenants:
            return False

        # Check explicit enable
        if self.flag_type == FeatureFlagType.TENANT_LIST:
            return tenant_id in self.enabled_tenants

        # Check global enable
        return self.is_enabled

    def is_enabled_for_user(self, user_id: int, tenant_id: Optional[int] = None) -> bool:
        """Check if flag is enabled for a specific user."""
        # Check explicit disable
        if user_id in self.disabled_users:
            return False
        if tenant_id and tenant_id in self.disabled_tenants:
            return False

        # Check explicit user enable
        if user_id in self.enabled_users:
            return True

        # Check tenant-based enable
        if self.flag_type == FeatureFlagType.TENANT_LIST:
            return tenant_id in self.enabled_tenants if tenant_id else False

        # Check percentage rollout
        if self.flag_type == FeatureFlagType.PERCENTAGE:
            # Use user_id to determine consistent bucket
            bucket = user_id % 100
            return bucket < self.percentage

        # Check global enable
        return self.is_enabled
