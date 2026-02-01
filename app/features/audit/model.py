# app/features/audit/model.py
"""
Audit log model for tracking user actions and system events.
"""

from enum import Enum

from tortoise import fields
from tortoise.models import Model


class AuditAction(str, Enum):
    """Types of auditable actions."""
    # Authentication
    LOGIN = "login"
    LOGOUT = "logout"
    LOGIN_FAILED = "login_failed"
    PASSWORD_CHANGE = "password_change"
    TOKEN_REFRESH = "token_refresh"

    # CRUD operations
    CREATE = "create"
    READ = "read"
    UPDATE = "update"
    DELETE = "delete"

    # Bulk operations
    BULK_CREATE = "bulk_create"
    BULK_UPDATE = "bulk_update"
    BULK_DELETE = "bulk_delete"

    # Task operations
    TASK_TRIGGERED = "task_triggered"
    TASK_REVOKED = "task_revoked"

    # Admin operations
    USER_ACTIVATED = "user_activated"
    USER_DEACTIVATED = "user_deactivated"
    ROLE_CHANGED = "role_changed"

    # System events
    EXPORT = "export"
    IMPORT = "import"
    WEBHOOK_SENT = "webhook_sent"

    # Other
    CUSTOM = "custom"


class AuditLog(Model):
    """
    Model for storing audit log entries.

    Tracks who did what, when, and from where.
    """
    id = fields.IntField(pk=True)

    # Who
    user = fields.ForeignKeyField(
        "models.User",
        related_name="audit_logs",
        null=True,
        on_delete=fields.SET_NULL,
    )
    user_email = fields.CharField(max_length=255, null=True, index=True)
    tenant = fields.ForeignKeyField(
        "models.Tenant",
        related_name="audit_logs",
        null=True,
        on_delete=fields.SET_NULL,
    )

    # What
    action = fields.CharEnumField(AuditAction, index=True)
    resource_type = fields.CharField(max_length=100, index=True)
    resource_id = fields.CharField(max_length=255, null=True, index=True)
    description = fields.TextField(null=True)

    # Details
    request_method = fields.CharField(max_length=10, null=True)
    request_path = fields.CharField(max_length=500, null=True)
    request_body = fields.JSONField(null=True)  # Sanitized request body
    response_status = fields.IntField(null=True)
    changes = fields.JSONField(null=True)  # Before/after for updates

    # Where
    ip_address = fields.CharField(max_length=45, null=True, index=True)
    user_agent = fields.CharField(max_length=500, null=True)
    correlation_id = fields.CharField(max_length=100, null=True, index=True)

    # When
    created_at = fields.DatetimeField(auto_now_add=True, index=True)

    # Additional metadata
    metadata = fields.JSONField(null=True)

    class Meta:
        table = "audit_logs"
        ordering = ["-created_at"]

    def __str__(self):
        return f"AuditLog({self.action}: {self.resource_type} by {self.user_email})"
