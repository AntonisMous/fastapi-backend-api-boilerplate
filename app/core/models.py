# app/core/models.py
"""
Base model mixins for common functionality.
"""

from tortoise import fields


class TenantAwareMixin:
    """Mixin for models that require tenant isolation."""
    tenant = fields.ForeignKeyField('models.Tenant', related_name='%(class)ss')


class TimestampMixin:
    """Mixin for created_at/updated_at timestamps."""
    created_at = fields.DatetimeField(auto_now_add=True)
    updated_at = fields.DatetimeField(auto_now=True)
