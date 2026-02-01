# app/features/notifications/service.py
"""
Notification service.
"""

import logging
from datetime import datetime, timezone
from typing import Optional

from app.features.notifications.model import (
    Notification,
    NotificationPreference,
    NotificationPriority,
    NotificationStatus,
    NotificationType,
    PushToken,
)

logger = logging.getLogger(__name__)


class NotificationService:
    """
    Service for managing notifications.

    Handles creating, reading, and managing notifications for users.
    """

    @staticmethod
    async def create(
        user_id: int,
        title: str,
        message: str,
        notification_type: NotificationType = NotificationType.INFO,
        priority: NotificationPriority = NotificationPriority.NORMAL,
        category: Optional[str] = None,
        action_url: Optional[str] = None,
        action_text: Optional[str] = None,
        source_type: Optional[str] = None,
        source_id: Optional[int] = None,
        data: Optional[dict] = None,
        expires_at: Optional[datetime] = None,
        send_push: bool = True,
    ) -> Notification:
        """
        Create a notification for a user.

        Args:
            user_id: Target user ID
            title: Notification title
            message: Notification message body
            notification_type: Type of notification
            priority: Priority level
            category: Category for grouping
            action_url: Optional link to related resource
            action_text: Optional button text for action
            source_type: Type of entity that triggered notification
            source_id: ID of source entity
            data: Additional structured data
            expires_at: Optional expiration datetime
            send_push: Whether to send push notification

        Returns:
            Created notification
        """
        notification = await Notification.create(
            user_id=user_id,
            title=title,
            message=message,
            notification_type=notification_type,
            priority=priority,
            category=category,
            action_url=action_url,
            action_text=action_text,
            source_type=source_type,
            source_id=source_id,
            data=data,
            expires_at=expires_at,
        )

        logger.info(f"Created notification {notification.id} for user {user_id}")

        # Send push notification if requested
        if send_push:
            await NotificationService._send_push(notification)

        return notification

    @staticmethod
    async def create_bulk(
        user_ids: list[int],
        title: str,
        message: str,
        notification_type: NotificationType = NotificationType.INFO,
        **kwargs,
    ) -> list[Notification]:
        """
        Create notifications for multiple users.

        Args:
            user_ids: List of target user IDs
            title: Notification title
            message: Notification message body
            **kwargs: Additional notification fields

        Returns:
            List of created notifications
        """
        notifications = []

        for user_id in user_ids:
            notification = await NotificationService.create(
                user_id=user_id,
                title=title,
                message=message,
                notification_type=notification_type,
                **kwargs,
            )
            notifications.append(notification)

        return notifications

    @staticmethod
    async def get_user_notifications(
        user_id: int,
        status: Optional[NotificationStatus] = None,
        category: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Notification]:
        """
        Get notifications for a user.

        Args:
            user_id: User ID
            status: Optional status filter
            category: Optional category filter
            limit: Max results
            offset: Result offset

        Returns:
            List of notifications
        """
        query = Notification.filter(user_id=user_id)

        # Filter out expired notifications
        now = datetime.now(timezone.utc)
        query = query.filter(
            expires_at__isnull=True
        ) | query.filter(
            expires_at__gt=now
        )

        if status:
            query = query.filter(status=status)

        if category:
            query = query.filter(category=category)

        return await query.order_by("-created_at").offset(offset).limit(limit)

    @staticmethod
    async def get_unread_count(user_id: int) -> int:
        """Get count of unread notifications for a user."""
        now = datetime.now(timezone.utc)
        return await Notification.filter(
            user_id=user_id,
            status=NotificationStatus.UNREAD,
        ).filter(
            expires_at__isnull=True
        ).count() + await Notification.filter(
            user_id=user_id,
            status=NotificationStatus.UNREAD,
            expires_at__gt=now,
        ).count()

    @staticmethod
    async def mark_as_read(notification_id: int, user_id: int) -> bool:
        """
        Mark a notification as read.

        Args:
            notification_id: Notification ID
            user_id: User ID (for ownership check)

        Returns:
            True if successful
        """
        notification = await Notification.get_or_none(
            id=notification_id,
            user_id=user_id,
        )

        if not notification:
            return False

        notification.status = NotificationStatus.READ
        notification.read_at = datetime.now(timezone.utc)
        await notification.save()

        return True

    @staticmethod
    async def mark_all_as_read(user_id: int) -> int:
        """
        Mark all notifications as read for a user.

        Returns:
            Number of notifications marked as read
        """
        count = await Notification.filter(
            user_id=user_id,
            status=NotificationStatus.UNREAD,
        ).update(
            status=NotificationStatus.READ,
            read_at=datetime.now(timezone.utc),
        )

        return count

    @staticmethod
    async def archive(notification_id: int, user_id: int) -> bool:
        """Archive a notification."""
        notification = await Notification.get_or_none(
            id=notification_id,
            user_id=user_id,
        )

        if not notification:
            return False

        notification.status = NotificationStatus.ARCHIVED
        await notification.save()

        return True

    @staticmethod
    async def delete(notification_id: int, user_id: int) -> bool:
        """Delete a notification."""
        deleted = await Notification.filter(
            id=notification_id,
            user_id=user_id,
        ).delete()

        return deleted > 0

    @staticmethod
    async def delete_old_notifications(days: int = 30) -> int:
        """
        Delete notifications older than specified days.

        Args:
            days: Age threshold in days

        Returns:
            Number of deleted notifications
        """
        from datetime import timedelta

        cutoff = datetime.now(timezone.utc) - timedelta(days=days)

        deleted = await Notification.filter(
            created_at__lt=cutoff,
        ).delete()

        logger.info(f"Deleted {deleted} old notifications")
        return deleted

    @staticmethod
    async def get_preferences(user_id: int) -> NotificationPreference:
        """Get or create notification preferences for a user."""
        preferences, _ = await NotificationPreference.get_or_create(
            user_id=user_id,
        )
        return preferences

    @staticmethod
    async def update_preferences(user_id: int, **updates) -> NotificationPreference:
        """Update notification preferences for a user."""
        preferences = await NotificationService.get_preferences(user_id)

        for key, value in updates.items():
            if hasattr(preferences, key):
                setattr(preferences, key, value)

        await preferences.save()
        return preferences

    @staticmethod
    async def register_push_token(
        user_id: int,
        token: str,
        platform: str,
        device_name: Optional[str] = None,
        device_id: Optional[str] = None,
    ) -> PushToken:
        """
        Register a push notification token.

        Args:
            user_id: User ID
            token: FCM/APNs token
            platform: Platform (ios, android, web)
            device_name: Optional device name
            device_id: Optional device identifier

        Returns:
            Created or updated token
        """
        # Check if token already exists
        existing = await PushToken.get_or_none(token=token)

        if existing:
            # Update existing token
            existing.user_id = user_id
            existing.platform = platform
            existing.device_name = device_name
            existing.device_id = device_id
            existing.is_active = True
            existing.last_used_at = datetime.now(timezone.utc)
            await existing.save()
            return existing

        # Create new token
        return await PushToken.create(
            user_id=user_id,
            token=token,
            platform=platform,
            device_name=device_name,
            device_id=device_id,
        )

    @staticmethod
    async def unregister_push_token(token: str) -> bool:
        """Unregister a push notification token."""
        deleted = await PushToken.filter(token=token).delete()
        return deleted > 0

    @staticmethod
    async def _send_push(notification: Notification) -> bool:
        """
        Send push notification.

        This is a placeholder for actual push notification implementation.
        Integrate with FCM, APNs, or a service like OneSignal.
        """
        # Check user preferences
        preferences = await NotificationService.get_preferences(notification.user_id)

        if not preferences.push_enabled:
            return False

        # Get active push tokens for user
        tokens = await PushToken.filter(
            user_id=notification.user_id,
            is_active=True,
        ).all()

        if not tokens:
            return False

        # TODO: Implement actual push notification sending
        # Example with Firebase Cloud Messaging:
        # from firebase_admin import messaging
        #
        # message = messaging.Message(
        #     notification=messaging.Notification(
        #         title=notification.title,
        #         body=notification.message,
        #     ),
        #     data=notification.data or {},
        #     token=token.token,
        # )
        # messaging.send(message)

        logger.debug(f"Would send push notification to {len(tokens)} devices")

        # Mark as sent
        notification.push_sent = True
        notification.push_sent_at = datetime.now(timezone.utc)
        await notification.save()

        return True
