# app/features/email/model.py
"""
Email log model for tracking sent emails.
"""

from enum import Enum
from typing import Optional

from tortoise import fields
from tortoise.models import Model


class EmailStatus(str, Enum):
    """Email delivery status."""
    PENDING = "pending"
    QUEUED = "queued"
    SENT = "sent"
    DELIVERED = "delivered"
    BOUNCED = "bounced"
    FAILED = "failed"


class EmailProvider(str, Enum):
    """Email provider types."""
    SMTP = "smtp"
    SENDGRID = "sendgrid"
    SES = "ses"
    CONSOLE = "console"  # For testing - logs to console


class EmailLog(Model):
    """
    Model for tracking sent emails.

    Stores email metadata and delivery status for auditing and debugging.
    """
    id = fields.IntField(pk=True)

    # Recipients
    to_email = fields.CharField(max_length=255, index=True)
    to_name = fields.CharField(max_length=255, null=True)
    cc = fields.JSONField(default=list)
    bcc = fields.JSONField(default=list)

    # Sender
    from_email = fields.CharField(max_length=255)
    from_name = fields.CharField(max_length=255, null=True)
    reply_to = fields.CharField(max_length=255, null=True)

    # Content
    subject = fields.CharField(max_length=500)
    template_name = fields.CharField(max_length=100, null=True, index=True)
    template_data = fields.JSONField(null=True)  # Template variables (sanitized)

    # Delivery info
    provider = fields.CharEnumField(EmailProvider, default=EmailProvider.SMTP)
    status = fields.CharEnumField(EmailStatus, default=EmailStatus.PENDING, index=True)
    message_id = fields.CharField(max_length=255, null=True, index=True)  # Provider message ID
    error_message = fields.TextField(null=True)

    # Tracking
    opened_at = fields.DatetimeField(null=True)
    clicked_at = fields.DatetimeField(null=True)
    bounced_at = fields.DatetimeField(null=True)

    # Retry info
    retry_count = fields.IntField(default=0)
    last_retry_at = fields.DatetimeField(null=True)

    # Context
    tenant = fields.ForeignKeyField(
        "models.Tenant",
        related_name="emails",
        null=True,
        on_delete=fields.SET_NULL,
    )
    user = fields.ForeignKeyField(
        "models.User",
        related_name="emails_received",
        null=True,
        on_delete=fields.SET_NULL,
    )

    # Metadata
    metadata = fields.JSONField(null=True)
    tags = fields.JSONField(default=list)

    # Timestamps
    created_at = fields.DatetimeField(auto_now_add=True)
    sent_at = fields.DatetimeField(null=True)
    updated_at = fields.DatetimeField(auto_now=True)

    class Meta:
        table = "email_logs"

    def __str__(self):
        return f"EmailLog({self.to_email}: {self.subject[:50]})"
