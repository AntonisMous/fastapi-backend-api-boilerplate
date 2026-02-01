# app/features/email/tasks.py
"""
Celery tasks for async email sending.
"""

from typing import Any, Dict, List, Optional

from app.core.celery_app import celery_app
from app.core.custom_logger import get_logger
from app.tasks.base import logged_task

logger = get_logger(__name__)


@logged_task(
    celery_app,
    name="app.tasks.email.send_email",
    max_retries=3,
)
async def send_email_task(
    self,
    to_email: str,
    subject: str,
    template_name: str,
    template_data: Dict[str, Any],
    to_name: Optional[str] = None,
    from_email: Optional[str] = None,
    from_name: Optional[str] = None,
    reply_to: Optional[str] = None,
    cc: Optional[List[str]] = None,
    bcc: Optional[List[str]] = None,
    tags: Optional[List[str]] = None,
    tenant_id: Optional[int] = None,
    user_id: Optional[int] = None,
    **kwargs,
) -> Dict[str, Any]:
    """
    Celery task to send an email asynchronously.

    Args:
        to_email: Recipient email
        subject: Email subject
        template_name: Template name
        template_data: Template variables
        ... (other email options)

    Returns:
        Dict with email_id and success status
    """
    from app.features.email.service import get_email_service

    service = get_email_service()

    email_log = await service.send_email(
        to_email=to_email,
        subject=subject,
        template_name=template_name,
        template_data=template_data,
        to_name=to_name,
        from_email=from_email,
        from_name=from_name,
        reply_to=reply_to,
        cc=cc,
        bcc=bcc,
        tags=tags,
        tenant_id=tenant_id,
        user_id=user_id,
    )

    return {
        "email_id": email_log.id,
        "success": email_log.status.value == "sent",
        "message_id": email_log.message_id,
    }


@logged_task(
    celery_app,
    name="app.tasks.email.send_welcome_email",
    max_retries=3,
)
async def send_welcome_email_task(
    self,
    to_email: str,
    user_name: str,
    verification_url: Optional[str] = None,
    tenant_id: Optional[int] = None,
    user_id: Optional[int] = None,
    **kwargs,
) -> Dict[str, Any]:
    """Send welcome email asynchronously."""
    from app.features.email.service import get_email_service

    service = get_email_service()

    email_log = await service.send_welcome_email(
        to_email=to_email,
        user_name=user_name,
        verification_url=verification_url,
        tenant_id=tenant_id,
        user_id=user_id,
    )

    return {
        "email_id": email_log.id,
        "success": email_log.status.value == "sent",
    }


@logged_task(
    celery_app,
    name="app.tasks.email.send_password_reset_email",
    max_retries=3,
)
async def send_password_reset_email_task(
    self,
    to_email: str,
    user_name: str,
    reset_url: str,
    expires_in_hours: int = 24,
    tenant_id: Optional[int] = None,
    user_id: Optional[int] = None,
    **kwargs,
) -> Dict[str, Any]:
    """Send password reset email asynchronously."""
    from app.features.email.service import get_email_service

    service = get_email_service()

    email_log = await service.send_password_reset_email(
        to_email=to_email,
        user_name=user_name,
        reset_url=reset_url,
        expires_in_hours=expires_in_hours,
        tenant_id=tenant_id,
        user_id=user_id,
    )

    return {
        "email_id": email_log.id,
        "success": email_log.status.value == "sent",
    }


@logged_task(
    celery_app,
    name="app.tasks.email.send_bulk_emails",
    max_retries=2,
)
async def send_bulk_emails_task(
    self,
    recipients: List[Dict[str, Any]],
    subject: str,
    template_name: str,
    common_data: Optional[Dict[str, Any]] = None,
    tenant_id: Optional[int] = None,
    **kwargs,
) -> Dict[str, Any]:
    """
    Send bulk emails to multiple recipients.

    Args:
        recipients: List of dicts with 'email', 'name', and optionally custom data
        subject: Email subject
        template_name: Template name
        common_data: Data common to all emails
        tenant_id: Tenant context

    Returns:
        Summary of sent/failed emails
    """
    from app.features.email.service import get_email_service
    from app.tasks.base import update_task_progress

    service = get_email_service()
    common_data = common_data or {}

    sent = 0
    failed = 0
    errors = []

    total = len(recipients)

    for i, recipient in enumerate(recipients):
        try:
            # Merge common data with recipient-specific data
            template_data = {
                **common_data,
                "user_name": recipient.get("name", ""),
                **recipient.get("data", {}),
            }

            await service.send_email(
                to_email=recipient["email"],
                to_name=recipient.get("name"),
                subject=subject,
                template_name=template_name,
                template_data=template_data,
                tenant_id=tenant_id,
            )

            sent += 1

        except Exception as e:
            failed += 1
            errors.append({
                "email": recipient["email"],
                "error": str(e),
            })
            logger.error(f"Failed to send email to {recipient['email']}: {e}")

        # Update progress
        await update_task_progress(
            self.request.id,
            current=i + 1,
            total=total,
            message=f"Sent {sent}/{total} emails",
        )

    return {
        "total": total,
        "sent": sent,
        "failed": failed,
        "errors": errors[:10],  # Limit errors in response
    }


# Convenience functions for queueing emails

def queue_email(
    to_email: str,
    subject: str,
    template_name: str,
    template_data: Dict[str, Any],
    **kwargs,
) -> str:
    """
    Queue an email for async sending.

    Returns the Celery task ID.
    """
    result = send_email_task.delay(
        to_email=to_email,
        subject=subject,
        template_name=template_name,
        template_data=template_data,
        **kwargs,
    )
    return result.id


def queue_welcome_email(to_email: str, user_name: str, **kwargs) -> str:
    """Queue a welcome email."""
    result = send_welcome_email_task.delay(
        to_email=to_email,
        user_name=user_name,
        **kwargs,
    )
    return result.id


def queue_password_reset_email(
    to_email: str,
    user_name: str,
    reset_url: str,
    **kwargs,
) -> str:
    """Queue a password reset email."""
    result = send_password_reset_email_task.delay(
        to_email=to_email,
        user_name=user_name,
        reset_url=reset_url,
        **kwargs,
    )
    return result.id
