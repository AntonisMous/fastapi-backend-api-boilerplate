# app/features/webhooks/service.py
"""
Webhook delivery service with retry logic.
"""

import asyncio
import json
import time
from datetime import datetime
from typing import Any, Dict, List, Optional
from uuid import uuid4

import httpx

from app.core.custom_logger import get_logger
from app.core.context import get_correlation_id
from app.features.webhooks.model import Webhook, WebhookDelivery, WebhookEvent
from app.features.webhooks.repository import (
    WebhookDeliveryRepository,
    WebhookRepository,
)

logger = get_logger(__name__)


class WebhookService:
    """Service for webhook delivery and management."""

    def __init__(self):
        self._http_client: Optional[httpx.AsyncClient] = None

    @property
    def http_client(self) -> httpx.AsyncClient:
        """Get or create HTTP client."""
        if self._http_client is None:
            self._http_client = httpx.AsyncClient(
                follow_redirects=False,  # Don't follow redirects for security
                verify=True,  # Verify SSL certificates
            )
        return self._http_client

    async def close(self):
        """Close the HTTP client."""
        if self._http_client:
            await self._http_client.aclose()
            self._http_client = None

    async def dispatch_event(
        self,
        event: str,
        payload: Dict[str, Any],
        tenant_id: Optional[int] = None,
    ) -> List[WebhookDelivery]:
        """
        Dispatch an event to all subscribed webhooks.

        Args:
            event: Event type (e.g., "item.created")
            payload: Event payload data
            tenant_id: Optional tenant ID to filter webhooks

        Returns:
            List of created delivery records
        """
        # Find all active webhooks for this event
        webhooks = await WebhookRepository.list_active_for_event(event)

        # Filter by tenant if specified
        if tenant_id is not None:
            webhooks = [w for w in webhooks if w.tenant_id == tenant_id or w.tenant_id is None]

        deliveries = []
        for webhook in webhooks:
            delivery = await self._create_and_send_delivery(webhook, event, payload)
            deliveries.append(delivery)

        return deliveries

    async def _create_and_send_delivery(
        self,
        webhook: Webhook,
        event: str,
        payload: Dict[str, Any],
    ) -> WebhookDelivery:
        """Create a delivery record and attempt to send it."""
        # Wrap payload with metadata
        full_payload = {
            "id": str(uuid4()),
            "event": event,
            "timestamp": datetime.utcnow().isoformat() + "Z",
            "data": payload,
        }

        # Create delivery record
        delivery = await WebhookDeliveryRepository.create(
            webhook=webhook,
            event=event,
            payload=full_payload,
        )

        # Attempt immediate delivery
        await self._attempt_delivery(delivery, webhook)

        return delivery

    async def _attempt_delivery(
        self,
        delivery: WebhookDelivery,
        webhook: Optional[Webhook] = None,
    ) -> bool:
        """
        Attempt to deliver a webhook.

        Returns True if successful, False otherwise.
        """
        if webhook is None:
            webhook = delivery.webhook

        payload_str = json.dumps(delivery.payload)
        signature = webhook.sign_payload(payload_str)

        headers = {
            "Content-Type": "application/json",
            "User-Agent": "FastAPI-Webhook-Service/1.0",
            "X-Webhook-ID": str(webhook.id),
            "X-Webhook-Event": delivery.event,
            "X-Webhook-Signature": signature,
            "X-Webhook-Timestamp": str(int(time.time())),
            "X-Correlation-ID": get_correlation_id() or str(uuid4()),
            **webhook.headers,
        }

        start_time = time.time()

        try:
            response = await self.http_client.post(
                webhook.url,
                content=payload_str,
                headers=headers,
                timeout=webhook.timeout_seconds,
            )

            duration_ms = int((time.time() - start_time) * 1000)

            if 200 <= response.status_code < 300:
                # Success
                await WebhookDeliveryRepository.mark_success(
                    delivery=delivery,
                    response_status_code=response.status_code,
                    response_body=response.text,
                    response_headers=dict(response.headers),
                    duration_ms=duration_ms,
                )
                await WebhookRepository.record_delivery_success(
                    webhook=webhook,
                    duration_ms=duration_ms,
                )
                logger.info(
                    f"Webhook delivered successfully",
                    extra={
                        "webhook_id": webhook.id,
                        "event": delivery.event,
                        "status_code": response.status_code,
                        "duration_ms": duration_ms,
                    },
                )
                return True
            else:
                # Non-2xx response
                error_msg = f"HTTP {response.status_code}: {response.text[:500]}"
                await WebhookDeliveryRepository.mark_failed(
                    delivery=delivery,
                    error_message=error_msg,
                    response_status_code=response.status_code,
                    response_body=response.text,
                )
                await WebhookRepository.record_delivery_failure(webhook, error_msg)
                logger.warning(
                    f"Webhook delivery failed with status {response.status_code}",
                    extra={
                        "webhook_id": webhook.id,
                        "event": delivery.event,
                        "status_code": response.status_code,
                    },
                )
                return False

        except httpx.TimeoutException as e:
            duration_ms = int((time.time() - start_time) * 1000)
            error_msg = f"Timeout after {duration_ms}ms"
            await WebhookDeliveryRepository.mark_failed(
                delivery=delivery,
                error_message=error_msg,
            )
            await WebhookRepository.record_delivery_failure(webhook, error_msg)
            logger.warning(
                f"Webhook delivery timed out",
                extra={"webhook_id": webhook.id, "event": delivery.event},
            )
            return False

        except httpx.RequestError as e:
            error_msg = f"Request error: {str(e)}"
            await WebhookDeliveryRepository.mark_failed(
                delivery=delivery,
                error_message=error_msg,
            )
            await WebhookRepository.record_delivery_failure(webhook, error_msg)
            logger.warning(
                f"Webhook delivery request error",
                extra={"webhook_id": webhook.id, "event": delivery.event, "error": str(e)},
            )
            return False

        except Exception as e:
            error_msg = f"Unexpected error: {str(e)}"
            await WebhookDeliveryRepository.mark_failed(
                delivery=delivery,
                error_message=error_msg,
            )
            await WebhookRepository.record_delivery_failure(webhook, error_msg)
            logger.error(
                f"Webhook delivery unexpected error",
                extra={"webhook_id": webhook.id, "event": delivery.event, "error": str(e)},
            )
            return False

    async def process_pending_retries(self, batch_size: int = 100) -> int:
        """
        Process pending webhook deliveries that are due for retry.

        Returns the number of deliveries processed.
        """
        deliveries = await WebhookDeliveryRepository.get_pending_retries(limit=batch_size)

        processed = 0
        for delivery in deliveries:
            await self._attempt_delivery(delivery)
            processed += 1

        if processed > 0:
            logger.info(f"Processed {processed} webhook retries")

        return processed

    async def test_webhook(self, webhook: Webhook) -> Dict[str, Any]:
        """
        Send a test event to a webhook.

        Returns delivery result details.
        """
        test_payload = {
            "message": "This is a test webhook delivery",
            "webhook_id": webhook.id,
            "webhook_name": webhook.name,
        }

        delivery = await self._create_and_send_delivery(
            webhook=webhook,
            event="webhook.test",
            payload=test_payload,
        )

        return {
            "delivery_id": delivery.id,
            "status": delivery.status,
            "response_status_code": delivery.response_status_code,
            "response_body": delivery.response_body,
            "error_message": delivery.error_message,
            "duration_ms": delivery.duration_ms,
        }


# Singleton instance
webhook_service = WebhookService()


# Convenience functions for dispatching events
async def dispatch_webhook(
    event: str,
    payload: Dict[str, Any],
    tenant_id: Optional[int] = None,
) -> List[WebhookDelivery]:
    """Dispatch a webhook event."""
    return await webhook_service.dispatch_event(event, payload, tenant_id)


async def dispatch_item_created(item_data: dict, tenant_id: int):
    """Dispatch item.created event."""
    await dispatch_webhook(WebhookEvent.ITEM_CREATED.value, item_data, tenant_id)


async def dispatch_item_updated(item_data: dict, tenant_id: int):
    """Dispatch item.updated event."""
    await dispatch_webhook(WebhookEvent.ITEM_UPDATED.value, item_data, tenant_id)


async def dispatch_item_deleted(item_id: int, tenant_id: int):
    """Dispatch item.deleted event."""
    await dispatch_webhook(
        WebhookEvent.ITEM_DELETED.value,
        {"item_id": item_id},
        tenant_id,
    )


async def dispatch_user_created(user_data: dict, tenant_id: Optional[int] = None):
    """Dispatch user.created event."""
    await dispatch_webhook(WebhookEvent.USER_CREATED.value, user_data, tenant_id)


async def dispatch_task_completed(task_data: dict, tenant_id: Optional[int] = None):
    """Dispatch task.completed event."""
    await dispatch_webhook(WebhookEvent.TASK_COMPLETED.value, task_data, tenant_id)


async def dispatch_task_failed(task_data: dict, tenant_id: Optional[int] = None):
    """Dispatch task.failed event."""
    await dispatch_webhook(WebhookEvent.TASK_FAILED.value, task_data, tenant_id)
