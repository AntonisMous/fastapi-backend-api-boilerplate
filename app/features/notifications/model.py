# app/features/notifications/model.py
"""
Notification models.
"""

from enum import Enum

from tortoise import fields
from tortoise.models import Model


class NotificationType(str, Enum):
    """Types of notifications."""
    INFO = "info"
    SUCCESS = "success"
    WARNING = "warning"
    ERROR = "error"
    SYSTEM = "system"
    TASK = "task"
    MENTION = "mention"
    COMMENT = "comment"
    SHARE = "share"


class NotificationStatus(str, Enum):
    """Notification status."""
    UNREAD = "unread"
    READ = "read"
    ARCHIVED = "archived"


class NotificationPriority(str, Enum):
    """Notification priority levels."""
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"
    URGENT = "urgent"


class Notification(Model):
    """
    In-app notification model.

    Stores notifications for users with read/unread tracking,
    categorization, and optional action links.
    """
    id = fields.IntField(pk=True)

    # Recipient
    user = fields.ForeignKeyField("models.User", related_name="notifications", on_delete=fields.CASCADE)

    # Content
    title = fields.CharField(max_length=255)
    message = fields.TextField()
    notification_type = fields.CharEnumField(NotificationType, max_length=20, default=NotificationType.INFO)
    priority = fields.CharEnumField(NotificationPriority, max_length=10, default=NotificationPriority.NORMAL)

    # Status
    status = fields.CharEnumField(NotificationStatus, max_length=10, default=NotificationStatus.UNREAD)

    # Optional action
    action_url = fields.CharField(max_length=500, null=True)  # Link to related resource
    action_text = fields.CharField(max_length=100, null=True)  # Button text

    # Context/metadata
    category = fields.CharField(max_length=50, null=True)  # For grouping
    data = fields.JSONField(null=True)  # Additional structured data

    # Source (what triggered the notification)
    source_type = fields.CharField(max_length=50, null=True)  # e.g., "item", "task", "user"
    source_id = fields.IntField(null=True)  # ID of the related entity

    # Push notification tracking
    push_sent = fields.BooleanField(default=False)
    push_sent_at = fields.DatetimeField(null=True)

    # Timestamps
    read_at = fields.DatetimeField(null=True)
    created_at = fields.DatetimeField(auto_now_add=True)
    expires_at = fields.DatetimeField(null=True)  # Optional expiration

    class Meta:
        table = "notifications"
        ordering = ["-created_at"]
        indexes = [
            ("user_id", "status"),
            ("user_id", "created_at"),
        ]

    def __str__(self):
        return f"Notification({self.id}: {self.title[:30]}...)"

    @property
    def is_read(self) -> bool:
        return self.status != NotificationStatus.UNREAD


class NotificationPreference(Model):
    """
    User notification preferences.

    Controls which notifications a user receives and through which channels.
    """
    id = fields.IntField(pk=True)

    # User
    user = fields.OneToOneField("models.User", related_name="notification_preferences", on_delete=fields.CASCADE)

    # In-app notifications
    in_app_enabled = fields.BooleanField(default=True)

    # Email notifications
    email_enabled = fields.BooleanField(default=True)
    email_digest = fields.CharField(max_length=20, default="instant")  # instant, daily, weekly, none

    # Push notifications
    push_enabled = fields.BooleanField(default=False)

    # Category preferences (JSON: {"category": boolean})
    category_preferences = fields.JSONField(default=dict)

    # Quiet hours (JSON: {"start": "22:00", "end": "08:00", "timezone": "UTC"})
    quiet_hours = fields.JSONField(null=True)

    # Timestamps
    created_at = fields.DatetimeField(auto_now_add=True)
    updated_at = fields.DatetimeField(auto_now=True)

    class Meta:
        table = "notification_preferences"


class PushToken(Model):
    """
    Push notification device tokens.

    Stores FCM/APNs tokens for push notifications.
    """
    id = fields.IntField(pk=True)

    user = fields.ForeignKeyField("models.User", related_name="push_tokens", on_delete=fields.CASCADE)

    # Token and platform
    token = fields.CharField(max_length=500, unique=True)
    platform = fields.CharField(max_length=20)  # ios, android, web

    # Device info
    device_name = fields.CharField(max_length=100, null=True)
    device_id = fields.CharField(max_length=100, null=True)

    # Status
    is_active = fields.BooleanField(default=True)
    last_used_at = fields.DatetimeField(null=True)

    created_at = fields.DatetimeField(auto_now_add=True)
    updated_at = fields.DatetimeField(auto_now=True)

    class Meta:
        table = "push_tokens"
        indexes = [
            ("user_id", "is_active"),
        ]
