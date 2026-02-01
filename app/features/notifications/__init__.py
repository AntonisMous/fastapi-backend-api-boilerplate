# app/features/notifications/__init__.py
"""
Notifications feature.

In-app notifications with read/unread status and optional push notification support.
"""

from app.features.notifications.model import Notification, NotificationType, NotificationStatus
from app.features.notifications.service import NotificationService

__all__ = [
    "Notification",
    "NotificationType",
    "NotificationStatus",
    "NotificationService",
]
