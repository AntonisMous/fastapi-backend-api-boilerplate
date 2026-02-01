# app/features/webhooks/model.py
"""
Webhook models for event notifications.
"""

import hashlib
import hmac
import secrets
from enum import Enum
from typing import Optional

from tortoise import fields
from tortoise.models import Model


class WebhookEvent(str, Enum):
    """Supported webhook events."""
    # Item events
    ITEM_CREATED = "item.created"
    ITEM_UPDATED = "item.updated"
    ITEM_DELETED = "item.deleted"

    # User events
    USER_CREATED = "user.created"
    USER_UPDATED = "user.updated"
    USER_DELETED = "user.deleted"
    USER_LOGIN = "user.login"

    # Task events
    TASK_STARTED = "task.started"
    TASK_COMPLETED = "task.completed"
    TASK_FAILED = "task.failed"

    # Tenant events
    TENANT_CREATED = "tenant.created"
    TENANT_UPDATED = "tenant.updated"

    # Generic
    CUSTOM = "custom"


class WebhookStatus(str, Enum):
    """Webhook endpoint status."""
    ACTIVE = "active"
    PAUSED = "paused"
    DISABLED = "disabled"  # Automatically disabled after too many failures


class Webhook(Model):
    """
    Webhook endpoint configuration.

    Stores webhook URLs and their subscribed events.
    """
    id = fields.IntField(pk=True)

    # Identification
    name = fields.CharField(max_length=200)
    description = fields.TextField(null=True)

    # Target
    url = fields.CharField(max_length=2048)

    # Security
    secret = fields.CharField(max_length=64)  # For HMAC signature

    # Configuration
    events = fields.JSONField(default=list)  # List of WebhookEvent values
    headers = fields.JSONField(default=dict)  # Custom headers to send

    # Status
    status = fields.CharEnumField(WebhookStatus, default=WebhookStatus.ACTIVE)

    # Retry configuration
    max_retries = fields.IntField(default=3)
    retry_delay_seconds = fields.IntField(default=60)
    timeout_seconds = fields.IntField(default=30)

    # Statistics
    total_deliveries = fields.IntField(default=0)
    successful_deliveries = fields.IntField(default=0)
    failed_deliveries = fields.IntField(default=0)
    consecutive_failures = fields.IntField(default=0)
    last_delivery_at = fields.DatetimeField(null=True)
    last_success_at = fields.DatetimeField(null=True)
    last_failure_at = fields.DatetimeField(null=True)
    last_error = fields.TextField(null=True)

    # Ownership
    tenant = fields.ForeignKeyField(
        "models.Tenant",
        related_name="webhooks",
        null=True,
        on_delete=fields.SET_NULL,
    )
    created_by_email = fields.CharField(max_length=255, null=True)

    # Timestamps
    created_at = fields.DatetimeField(auto_now_add=True)
    updated_at = fields.DatetimeField(auto_now=True)

    class Meta:
        table = "webhooks"

    def __str__(self):
        return f"Webhook({self.name}: {self.url})"

    @classmethod
    def generate_secret(cls) -> str:
        """Generate a secure webhook secret."""
        return secrets.token_hex(32)

    def sign_payload(self, payload: str) -> str:
        """
        Generate HMAC-SHA256 signature for a payload.

        The signature should be sent in X-Webhook-Signature header.
        """
        signature = hmac.new(
            self.secret.encode(),
            payload.encode(),
            hashlib.sha256,
        ).hexdigest()
        return f"sha256={signature}"

    @staticmethod
    def verify_signature(payload: str, signature: str, secret: str) -> bool:
        """Verify a webhook signature."""
        expected = hmac.new(
            secret.encode(),
            payload.encode(),
            hashlib.sha256,
        ).hexdigest()
        expected_signature = f"sha256={expected}"
        return hmac.compare_digest(signature, expected_signature)

    def is_subscribed_to(self, event: str) -> bool:
        """Check if this webhook is subscribed to an event."""
        if not self.events:
            return False
        # Support wildcard subscriptions (e.g., "item.*")
        for subscribed in self.events:
            if subscribed == event:
                return True
            if subscribed.endswith(".*"):
                prefix = subscribed[:-1]  # Remove "*"
                if event.startswith(prefix):
                    return True
        return False


class WebhookDelivery(Model):
    """
    Record of a webhook delivery attempt.
    """
    id = fields.IntField(pk=True)

    # References
    webhook = fields.ForeignKeyField(
        "models.Webhook",
        related_name="deliveries",
        on_delete=fields.CASCADE,
    )

    # Event details
    event = fields.CharField(max_length=100, index=True)
    payload = fields.JSONField()

    # Delivery status
    status = fields.CharField(max_length=20, index=True)  # pending, success, failed
    attempt_count = fields.IntField(default=0)
    max_attempts = fields.IntField(default=3)

    # Response details
    response_status_code = fields.IntField(null=True)
    response_body = fields.TextField(null=True)
    response_headers = fields.JSONField(null=True)

    # Timing
    duration_ms = fields.IntField(null=True)

    # Error tracking
    error_message = fields.TextField(null=True)

    # Scheduling
    next_retry_at = fields.DatetimeField(null=True, index=True)

    # Timestamps
    created_at = fields.DatetimeField(auto_now_add=True)
    delivered_at = fields.DatetimeField(null=True)

    class Meta:
        table = "webhook_deliveries"
        ordering = ["-created_at"]

    def __str__(self):
        return f"WebhookDelivery({self.event}: {self.status})"
