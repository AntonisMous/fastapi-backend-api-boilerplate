# app/features/ip_filter/model.py
"""
IP filtering models.
"""

from enum import Enum

from tortoise import fields
from tortoise.models import Model


class IPRuleType(str, Enum):
    """Type of IP rule."""
    ALLOW = "allow"
    BLOCK = "block"


class IPRule(Model):
    """
    IP filtering rule.

    Supports both individual IPs and CIDR ranges.
    Rules can be global (tenant_id=None) or tenant-specific.
    """
    id = fields.IntField(pk=True)

    # Rule type
    rule_type = fields.CharEnumField(IPRuleType, max_length=10)

    # IP or CIDR range (e.g., "192.168.1.1" or "10.0.0.0/8")
    ip_address = fields.CharField(max_length=45)  # IPv6 can be 45 chars
    cidr = fields.IntField(null=True)  # CIDR notation (e.g., 24 for /24)

    # Optional tenant scope (null = global rule)
    tenant = fields.ForeignKeyField(
        "models.Tenant",
        related_name="ip_rules",
        null=True,
        on_delete=fields.CASCADE,
    )

    # Metadata
    description = fields.CharField(max_length=255, null=True)
    created_by = fields.ForeignKeyField(
        "models.User",
        related_name="created_ip_rules",
        null=True,
        on_delete=fields.SET_NULL,
    )

    # Status
    is_active = fields.BooleanField(default=True)

    # Expiration (optional)
    expires_at = fields.DatetimeField(null=True)

    # Timestamps
    created_at = fields.DatetimeField(auto_now_add=True)
    updated_at = fields.DatetimeField(auto_now=True)

    class Meta:
        table = "ip_rules"
        indexes = [
            ("tenant_id", "rule_type", "is_active"),
        ]

    def __str__(self):
        cidr_str = f"/{self.cidr}" if self.cidr else ""
        return f"{self.rule_type.value}: {self.ip_address}{cidr_str}"

    @property
    def cidr_notation(self) -> str:
        """Get the full CIDR notation."""
        if self.cidr:
            return f"{self.ip_address}/{self.cidr}"
        return self.ip_address
