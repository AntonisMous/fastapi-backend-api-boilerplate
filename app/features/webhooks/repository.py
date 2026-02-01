# app/features/webhooks/repository.py
"""
Repository for webhook operations.
"""

from datetime import datetime, timedelta
from typing import List, Optional

from app.features.webhooks.model import (
    Webhook,
    WebhookDelivery,
    WebhookEvent,
    WebhookStatus,
)


class WebhookRepository:
    """Repository for Webhook CRUD operations."""

    @staticmethod
    async def create(
        name: str,
        url: str,
        events: List[str],
        tenant_id: Optional[int] = None,
        created_by_email: Optional[str] = None,
        description: Optional[str] = None,
        headers: Optional[dict] = None,
        max_retries: int = 3,
        timeout_seconds: int = 30,
    ) -> Webhook:
        """Create a new webhook."""
        secret = Webhook.generate_secret()

        return await Webhook.create(
            name=name,
            url=url,
            secret=secret,
            events=events,
            tenant_id=tenant_id,
            created_by_email=created_by_email,
            description=description,
            headers=headers or {},
            max_retries=max_retries,
            timeout_seconds=timeout_seconds,
        )

    @staticmethod
    async def get_by_id(webhook_id: int, tenant_id: Optional[int] = None) -> Optional[Webhook]:
        """Get a webhook by ID."""
        query = Webhook.filter(id=webhook_id)
        if tenant_id is not None:
            query = query.filter(tenant_id=tenant_id)
        return await query.first()

    @staticmethod
    async def list_for_tenant(
        tenant_id: int,
        status: Optional[WebhookStatus] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> List[Webhook]:
        """List webhooks for a tenant."""
        query = Webhook.filter(tenant_id=tenant_id)

        if status:
            query = query.filter(status=status)

        return await query.order_by("-created_at").offset(offset).limit(limit)

    @staticmethod
    async def list_active_for_event(event: str) -> List[Webhook]:
        """
        Get all active webhooks subscribed to an event.

        Note: This loads all active webhooks and filters in Python
        because JSON array queries vary by database.
        """
        webhooks = await Webhook.filter(status=WebhookStatus.ACTIVE).all()
        return [w for w in webhooks if w.is_subscribed_to(event)]

    @staticmethod
    async def update(webhook_id: int, **updates) -> Optional[Webhook]:
        """Update a webhook."""
        webhook = await Webhook.get_or_none(id=webhook_id)
        if not webhook:
            return None

        for field, value in updates.items():
            if hasattr(webhook, field):
                setattr(webhook, field, value)

        await webhook.save()
        return webhook

    @staticmethod
    async def regenerate_secret(webhook_id: int) -> Optional[str]:
        """Regenerate the secret for a webhook."""
        webhook = await Webhook.get_or_none(id=webhook_id)
        if not webhook:
            return None

        new_secret = Webhook.generate_secret()
        webhook.secret = new_secret
        await webhook.save()
        return new_secret

    @staticmethod
    async def delete(webhook_id: int) -> bool:
        """Delete a webhook."""
        webhook = await Webhook.get_or_none(id=webhook_id)
        if not webhook:
            return False

        await webhook.delete()
        return True

    @staticmethod
    async def record_delivery_success(
        webhook: Webhook,
        duration_ms: int,
    ) -> None:
        """Record a successful delivery."""
        webhook.total_deliveries += 1
        webhook.successful_deliveries += 1
        webhook.consecutive_failures = 0
        webhook.last_delivery_at = datetime.utcnow()
        webhook.last_success_at = datetime.utcnow()
        await webhook.save()

    @staticmethod
    async def record_delivery_failure(
        webhook: Webhook,
        error: str,
        auto_disable_threshold: int = 10,
    ) -> None:
        """Record a failed delivery."""
        webhook.total_deliveries += 1
        webhook.failed_deliveries += 1
        webhook.consecutive_failures += 1
        webhook.last_delivery_at = datetime.utcnow()
        webhook.last_failure_at = datetime.utcnow()
        webhook.last_error = error

        # Auto-disable after too many consecutive failures
        if webhook.consecutive_failures >= auto_disable_threshold:
            webhook.status = WebhookStatus.DISABLED

        await webhook.save()

    @staticmethod
    async def count_for_tenant(tenant_id: int) -> int:
        """Count webhooks for a tenant."""
        return await Webhook.filter(tenant_id=tenant_id).count()


class WebhookDeliveryRepository:
    """Repository for WebhookDelivery operations."""

    @staticmethod
    async def create(
        webhook: Webhook,
        event: str,
        payload: dict,
    ) -> WebhookDelivery:
        """Create a new delivery record."""
        return await WebhookDelivery.create(
            webhook=webhook,
            event=event,
            payload=payload,
            status="pending",
            max_attempts=webhook.max_retries,
        )

    @staticmethod
    async def get_by_id(delivery_id: int) -> Optional[WebhookDelivery]:
        """Get a delivery by ID."""
        return await WebhookDelivery.get_or_none(id=delivery_id).prefetch_related("webhook")

    @staticmethod
    async def list_for_webhook(
        webhook_id: int,
        status: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> List[WebhookDelivery]:
        """List deliveries for a webhook."""
        query = WebhookDelivery.filter(webhook_id=webhook_id)

        if status:
            query = query.filter(status=status)

        return await query.order_by("-created_at").offset(offset).limit(limit)

    @staticmethod
    async def get_pending_retries(limit: int = 100) -> List[WebhookDelivery]:
        """Get deliveries that need to be retried."""
        now = datetime.utcnow()
        return await WebhookDelivery.filter(
            status="pending",
            next_retry_at__lte=now,
        ).prefetch_related("webhook").limit(limit)

    @staticmethod
    async def mark_success(
        delivery: WebhookDelivery,
        response_status_code: int,
        response_body: Optional[str],
        response_headers: Optional[dict],
        duration_ms: int,
    ) -> WebhookDelivery:
        """Mark a delivery as successful."""
        delivery.status = "success"
        delivery.attempt_count += 1
        delivery.response_status_code = response_status_code
        delivery.response_body = response_body[:10000] if response_body else None
        delivery.response_headers = response_headers
        delivery.duration_ms = duration_ms
        delivery.delivered_at = datetime.utcnow()
        await delivery.save()
        return delivery

    @staticmethod
    async def mark_failed(
        delivery: WebhookDelivery,
        error_message: str,
        response_status_code: Optional[int] = None,
        response_body: Optional[str] = None,
    ) -> WebhookDelivery:
        """Mark a delivery attempt as failed."""
        delivery.attempt_count += 1
        delivery.error_message = error_message
        delivery.response_status_code = response_status_code
        delivery.response_body = response_body[:10000] if response_body else None

        # Check if we should retry
        if delivery.attempt_count >= delivery.max_attempts:
            delivery.status = "failed"
        else:
            # Calculate next retry with exponential backoff
            delay = delivery.webhook.retry_delay_seconds * (2 ** (delivery.attempt_count - 1))
            delivery.next_retry_at = datetime.utcnow() + timedelta(seconds=delay)

        await delivery.save()
        return delivery

    @staticmethod
    async def delete_old_deliveries(days: int = 30) -> int:
        """Delete delivery records older than specified days."""
        cutoff = datetime.utcnow() - timedelta(days=days)
        count = await WebhookDelivery.filter(created_at__lt=cutoff).delete()
        return count

    @staticmethod
    async def get_delivery_stats(webhook_id: int) -> dict:
        """Get delivery statistics for a webhook."""
        total = await WebhookDelivery.filter(webhook_id=webhook_id).count()
        success = await WebhookDelivery.filter(webhook_id=webhook_id, status="success").count()
        failed = await WebhookDelivery.filter(webhook_id=webhook_id, status="failed").count()
        pending = await WebhookDelivery.filter(webhook_id=webhook_id, status="pending").count()

        return {
            "total": total,
            "success": success,
            "failed": failed,
            "pending": pending,
            "success_rate": (success / total * 100) if total > 0 else 0,
        }
