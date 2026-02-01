# app/features/notifications/v1/routes.py
"""
Notifications API endpoints.
"""

from typing import Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from app.core.context import get_correlation_id
from app.dependencies.auth import get_current_active_user
from app.features.notifications.model import NotificationStatus
from app.features.notifications.service import NotificationService
from app.features.users.model import User
from app.utils.response import create_success_response

router = APIRouter()


class NotificationPreferencesUpdate(BaseModel):
    """Update notification preferences."""
    in_app_enabled: Optional[bool] = None
    email_enabled: Optional[bool] = None
    email_digest: Optional[str] = Field(None, pattern="^(instant|daily|weekly|none)$")
    push_enabled: Optional[bool] = None
    category_preferences: Optional[dict] = None
    quiet_hours: Optional[dict] = None


class RegisterPushTokenRequest(BaseModel):
    """Register a push notification token."""
    token: str = Field(..., min_length=10)
    platform: str = Field(..., pattern="^(ios|android|web)$")
    device_name: Optional[str] = None
    device_id: Optional[str] = None


@router.get("", summary="Get notifications")
async def get_notifications(
    status: Optional[NotificationStatus] = None,
    category: Optional[str] = None,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(get_current_active_user),
):
    """
    Get notifications for the current user.

    Filters:
    - status: Filter by notification status (unread, read, archived)
    - category: Filter by category
    """
    notifications = await NotificationService.get_user_notifications(
        user_id=current_user.id,
        status=status,
        category=category,
        limit=limit,
        offset=offset,
    )

    unread_count = await NotificationService.get_unread_count(current_user.id)

    return create_success_response(
        {
            "notifications": [
                {
                    "id": n.id,
                    "title": n.title,
                    "message": n.message,
                    "type": n.notification_type.value,
                    "priority": n.priority.value,
                    "status": n.status.value,
                    "category": n.category,
                    "action_url": n.action_url,
                    "action_text": n.action_text,
                    "data": n.data,
                    "is_read": n.is_read,
                    "created_at": n.created_at.isoformat(),
                    "read_at": n.read_at.isoformat() if n.read_at else None,
                }
                for n in notifications
            ],
            "unread_count": unread_count,
            "limit": limit,
            "offset": offset,
        },
        request_id=get_correlation_id(),
    )


@router.get("/unread-count", summary="Get unread notification count")
async def get_unread_count(
    current_user: User = Depends(get_current_active_user),
):
    """Get the count of unread notifications."""
    count = await NotificationService.get_unread_count(current_user.id)

    return create_success_response(
        {"unread_count": count},
        request_id=get_correlation_id(),
    )


@router.post("/{notification_id}/read", summary="Mark notification as read")
async def mark_as_read(
    notification_id: int,
    current_user: User = Depends(get_current_active_user),
):
    """Mark a specific notification as read."""
    success = await NotificationService.mark_as_read(notification_id, current_user.id)

    return create_success_response(
        {"success": success},
        request_id=get_correlation_id(),
    )


@router.post("/read-all", summary="Mark all notifications as read")
async def mark_all_as_read(
    current_user: User = Depends(get_current_active_user),
):
    """Mark all notifications as read."""
    count = await NotificationService.mark_all_as_read(current_user.id)

    return create_success_response(
        {"marked_read": count},
        request_id=get_correlation_id(),
    )


@router.post("/{notification_id}/archive", summary="Archive notification")
async def archive_notification(
    notification_id: int,
    current_user: User = Depends(get_current_active_user),
):
    """Archive a notification."""
    success = await NotificationService.archive(notification_id, current_user.id)

    return create_success_response(
        {"success": success},
        request_id=get_correlation_id(),
    )


@router.delete("/{notification_id}", summary="Delete notification")
async def delete_notification(
    notification_id: int,
    current_user: User = Depends(get_current_active_user),
):
    """Delete a notification."""
    success = await NotificationService.delete(notification_id, current_user.id)

    return create_success_response(
        {"success": success},
        request_id=get_correlation_id(),
    )


@router.get("/preferences", summary="Get notification preferences")
async def get_preferences(
    current_user: User = Depends(get_current_active_user),
):
    """Get notification preferences for the current user."""
    preferences = await NotificationService.get_preferences(current_user.id)

    return create_success_response(
        {
            "in_app_enabled": preferences.in_app_enabled,
            "email_enabled": preferences.email_enabled,
            "email_digest": preferences.email_digest,
            "push_enabled": preferences.push_enabled,
            "category_preferences": preferences.category_preferences,
            "quiet_hours": preferences.quiet_hours,
        },
        request_id=get_correlation_id(),
    )


@router.patch("/preferences", summary="Update notification preferences")
async def update_preferences(
    payload: NotificationPreferencesUpdate,
    current_user: User = Depends(get_current_active_user),
):
    """Update notification preferences."""
    updates = payload.model_dump(exclude_none=True)

    preferences = await NotificationService.update_preferences(
        current_user.id,
        **updates,
    )

    return create_success_response(
        {
            "in_app_enabled": preferences.in_app_enabled,
            "email_enabled": preferences.email_enabled,
            "email_digest": preferences.email_digest,
            "push_enabled": preferences.push_enabled,
            "category_preferences": preferences.category_preferences,
            "quiet_hours": preferences.quiet_hours,
        },
        request_id=get_correlation_id(),
    )


@router.post("/push-token", summary="Register push notification token")
async def register_push_token(
    payload: RegisterPushTokenRequest,
    current_user: User = Depends(get_current_active_user),
):
    """Register a device for push notifications."""
    token = await NotificationService.register_push_token(
        user_id=current_user.id,
        token=payload.token,
        platform=payload.platform,
        device_name=payload.device_name,
        device_id=payload.device_id,
    )

    return create_success_response(
        {
            "id": token.id,
            "platform": token.platform,
            "device_name": token.device_name,
        },
        request_id=get_correlation_id(),
    )


@router.delete("/push-token/{token}", summary="Unregister push notification token")
async def unregister_push_token(
    token: str,
    current_user: User = Depends(get_current_active_user),
):
    """Unregister a device from push notifications."""
    success = await NotificationService.unregister_push_token(token)

    return create_success_response(
        {"success": success},
        request_id=get_correlation_id(),
    )
