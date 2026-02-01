# app/features/impersonation/model.py
"""
User impersonation models.
"""

from tortoise import fields
from tortoise.models import Model


class ImpersonationLog(Model):
    """
    Audit log for user impersonation sessions.

    Records when an admin impersonates another user, including
    the duration and reason for impersonation.
    """
    id = fields.IntField(pk=True)

    # Admin who is impersonating
    admin_user = fields.ForeignKeyField(
        "models.User",
        related_name="impersonation_sessions",
        on_delete=fields.CASCADE,
    )

    # User being impersonated
    target_user = fields.ForeignKeyField(
        "models.User",
        related_name="impersonated_sessions",
        on_delete=fields.CASCADE,
    )

    # Impersonation token (for tracking)
    session_id = fields.CharField(max_length=64, unique=True, index=True)

    # Reason for impersonation (required for audit)
    reason = fields.CharField(max_length=500)

    # Request context
    ip_address = fields.CharField(max_length=45, null=True)
    user_agent = fields.CharField(max_length=500, null=True)

    # Session status
    is_active = fields.BooleanField(default=True)

    # Timestamps
    started_at = fields.DatetimeField(auto_now_add=True)
    ended_at = fields.DatetimeField(null=True)

    class Meta:
        table = "impersonation_logs"
        ordering = ["-started_at"]

    def __str__(self):
        return f"Impersonation({self.admin_user_id} -> {self.target_user_id})"

    @property
    def duration_seconds(self) -> int:
        """Get the duration of the impersonation session in seconds."""
        if self.ended_at:
            return int((self.ended_at - self.started_at).total_seconds())
        return 0
