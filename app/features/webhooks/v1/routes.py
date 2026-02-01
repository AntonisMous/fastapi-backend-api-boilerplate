# app/features/webhooks/v1/routes.py
"""
Webhook management API endpoints.
"""

from typing import List, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, HttpUrl

from app.core.context import get_correlation_id
from app.core.exceptions import ApplicationException
from app.dependencies.auth import get_current_active_user, get_current_tenant
from app.features.tenants.model import Tenant
from app.features.users.model import User
from app.features.webhooks.model import WebhookEvent, WebhookStatus
from app.features.webhooks.repository import (
    WebhookDeliveryRepository,
    WebhookRepository,
)
from app.features.webhooks.service import webhook_service
from app.utils.response import create_success_response

router = APIRouter()


# Request/Response schemas
class WebhookCreate(BaseModel):
    """Schema for creating a webhook."""
    name: str = Field(..., min_length=1, max_length=200)
    url: str = Field(..., min_length=1, max_length=2048)
    events: List[str] = Field(..., min_items=1)
    description: Optional[str] = None
    headers: Optional[dict] = None
    max_retries: int = Field(default=3, ge=0, le=10)
    timeout_seconds: int = Field(default=30, ge=5, le=120)


class WebhookUpdate(BaseModel):
    """Schema for updating a webhook."""
    name: Optional[str] = Field(None, min_length=1, max_length=200)
    url: Optional[str] = Field(None, min_length=1, max_length=2048)
    events: Optional[List[str]] = None
    description: Optional[str] = None
    headers: Optional[dict] = None
    status: Optional[str] = None
    max_retries: Optional[int] = Field(None, ge=0, le=10)
    timeout_seconds: Optional[int] = Field(None, ge=5, le=120)


@router.get("/", summary="List webhooks")
async def list_webhooks(
    status: Optional[str] = None,
    limit: int = 100,
    offset: int = 0,
    current_user: User = Depends(get_current_active_user),
    tenant: Tenant = Depends(get_current_tenant),
):
    """List all webhooks for the current tenant."""
    webhook_status = None
    if status:
        try:
            webhook_status = WebhookStatus(status)
        except ValueError:
            raise ApplicationException(
                status_code=400,
                detail=f"Invalid status: {status}. Valid values: {[s.value for s in WebhookStatus]}",
            )

    webhooks = await WebhookRepository.list_for_tenant(
        tenant_id=tenant.id,
        status=webhook_status,
        limit=limit,
        offset=offset,
    )

    return create_success_response(
        {
            "webhooks": [
                {
                    "id": w.id,
                    "name": w.name,
                    "url": w.url,
                    "events": w.events,
                    "status": w.status.value,
                    "total_deliveries": w.total_deliveries,
                    "successful_deliveries": w.successful_deliveries,
                    "failed_deliveries": w.failed_deliveries,
                    "last_delivery_at": w.last_delivery_at.isoformat() if w.last_delivery_at else None,
                    "created_at": w.created_at.isoformat(),
                }
                for w in webhooks
            ],
            "limit": limit,
            "offset": offset,
        },
        request_id=get_correlation_id(),
    )


@router.post("/", summary="Create webhook")
async def create_webhook(
    data: WebhookCreate,
    current_user: User = Depends(get_current_active_user),
    tenant: Tenant = Depends(get_current_tenant),
):
    """Create a new webhook."""
    # Validate events
    valid_events = [e.value for e in WebhookEvent]
    for event in data.events:
        # Allow wildcard patterns like "item.*"
        if event.endswith(".*"):
            prefix = event[:-2]
            if not any(e.startswith(prefix + ".") for e in valid_events):
                raise ApplicationException(
                    status_code=400,
                    detail=f"Invalid event pattern: {event}",
                )
        elif event not in valid_events:
            raise ApplicationException(
                status_code=400,
                detail=f"Invalid event: {event}. Valid events: {valid_events}",
            )

    # Check webhook limit per tenant (e.g., max 50)
    count = await WebhookRepository.count_for_tenant(tenant.id)
    if count >= 50:
        raise ApplicationException(
            status_code=400,
            detail="Maximum webhook limit (50) reached for this tenant",
        )

    webhook = await WebhookRepository.create(
        name=data.name,
        url=data.url,
        events=data.events,
        tenant_id=tenant.id,
        created_by_email=current_user.email,
        description=data.description,
        headers=data.headers,
        max_retries=data.max_retries,
        timeout_seconds=data.timeout_seconds,
    )

    return create_success_response(
        {
            "id": webhook.id,
            "name": webhook.name,
            "url": webhook.url,
            "events": webhook.events,
            "secret": webhook.secret,  # Only returned on creation
            "status": webhook.status.value,
            "created_at": webhook.created_at.isoformat(),
        },
        request_id=get_correlation_id(),
    )


@router.get("/events", summary="List available events")
async def list_events(
    current_user: User = Depends(get_current_active_user),
):
    """List all available webhook events."""
    events = [
        {
            "event": e.value,
            "description": e.name.replace("_", " ").title(),
        }
        for e in WebhookEvent
    ]

    return create_success_response(
        {"events": events},
        request_id=get_correlation_id(),
    )


@router.get("/{webhook_id}", summary="Get webhook")
async def get_webhook(
    webhook_id: int,
    current_user: User = Depends(get_current_active_user),
    tenant: Tenant = Depends(get_current_tenant),
):
    """Get webhook details."""
    webhook = await WebhookRepository.get_by_id(webhook_id, tenant_id=tenant.id)

    if not webhook:
        raise ApplicationException(
            status_code=404,
            detail="Webhook not found",
        )

    return create_success_response(
        {
            "id": webhook.id,
            "name": webhook.name,
            "description": webhook.description,
            "url": webhook.url,
            "events": webhook.events,
            "headers": webhook.headers,
            "status": webhook.status.value,
            "max_retries": webhook.max_retries,
            "timeout_seconds": webhook.timeout_seconds,
            "total_deliveries": webhook.total_deliveries,
            "successful_deliveries": webhook.successful_deliveries,
            "failed_deliveries": webhook.failed_deliveries,
            "consecutive_failures": webhook.consecutive_failures,
            "last_delivery_at": webhook.last_delivery_at.isoformat() if webhook.last_delivery_at else None,
            "last_success_at": webhook.last_success_at.isoformat() if webhook.last_success_at else None,
            "last_failure_at": webhook.last_failure_at.isoformat() if webhook.last_failure_at else None,
            "last_error": webhook.last_error,
            "created_by_email": webhook.created_by_email,
            "created_at": webhook.created_at.isoformat(),
            "updated_at": webhook.updated_at.isoformat(),
        },
        request_id=get_correlation_id(),
    )


@router.put("/{webhook_id}", summary="Update webhook")
async def update_webhook(
    webhook_id: int,
    data: WebhookUpdate,
    current_user: User = Depends(get_current_active_user),
    tenant: Tenant = Depends(get_current_tenant),
):
    """Update a webhook."""
    webhook = await WebhookRepository.get_by_id(webhook_id, tenant_id=tenant.id)

    if not webhook:
        raise ApplicationException(
            status_code=404,
            detail="Webhook not found",
        )

    updates = data.model_dump(exclude_unset=True)

    # Validate status if provided
    if "status" in updates:
        try:
            updates["status"] = WebhookStatus(updates["status"])
        except ValueError:
            raise ApplicationException(
                status_code=400,
                detail=f"Invalid status. Valid values: {[s.value for s in WebhookStatus]}",
            )
        # Reset consecutive failures when re-enabling
        if updates["status"] == WebhookStatus.ACTIVE:
            updates["consecutive_failures"] = 0

    webhook = await WebhookRepository.update(webhook_id, **updates)

    return create_success_response(
        {
            "id": webhook.id,
            "name": webhook.name,
            "status": webhook.status.value,
            "updated_at": webhook.updated_at.isoformat(),
        },
        request_id=get_correlation_id(),
    )


@router.delete("/{webhook_id}", summary="Delete webhook")
async def delete_webhook(
    webhook_id: int,
    current_user: User = Depends(get_current_active_user),
    tenant: Tenant = Depends(get_current_tenant),
):
    """Delete a webhook."""
    webhook = await WebhookRepository.get_by_id(webhook_id, tenant_id=tenant.id)

    if not webhook:
        raise ApplicationException(
            status_code=404,
            detail="Webhook not found",
        )

    await WebhookRepository.delete(webhook_id)

    return create_success_response(
        {"message": "Webhook deleted"},
        request_id=get_correlation_id(),
    )


@router.post("/{webhook_id}/regenerate-secret", summary="Regenerate webhook secret")
async def regenerate_secret(
    webhook_id: int,
    current_user: User = Depends(get_current_active_user),
    tenant: Tenant = Depends(get_current_tenant),
):
    """Regenerate the secret for a webhook."""
    webhook = await WebhookRepository.get_by_id(webhook_id, tenant_id=tenant.id)

    if not webhook:
        raise ApplicationException(
            status_code=404,
            detail="Webhook not found",
        )

    new_secret = await WebhookRepository.regenerate_secret(webhook_id)

    return create_success_response(
        {
            "webhook_id": webhook_id,
            "secret": new_secret,
        },
        request_id=get_correlation_id(),
    )


@router.post("/{webhook_id}/test", summary="Test webhook")
async def test_webhook(
    webhook_id: int,
    current_user: User = Depends(get_current_active_user),
    tenant: Tenant = Depends(get_current_tenant),
):
    """Send a test event to a webhook."""
    webhook = await WebhookRepository.get_by_id(webhook_id, tenant_id=tenant.id)

    if not webhook:
        raise ApplicationException(
            status_code=404,
            detail="Webhook not found",
        )

    result = await webhook_service.test_webhook(webhook)

    return create_success_response(
        result,
        request_id=get_correlation_id(),
    )


@router.get("/{webhook_id}/deliveries", summary="List webhook deliveries")
async def list_deliveries(
    webhook_id: int,
    status: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
    current_user: User = Depends(get_current_active_user),
    tenant: Tenant = Depends(get_current_tenant),
):
    """List deliveries for a webhook."""
    webhook = await WebhookRepository.get_by_id(webhook_id, tenant_id=tenant.id)

    if not webhook:
        raise ApplicationException(
            status_code=404,
            detail="Webhook not found",
        )

    deliveries = await WebhookDeliveryRepository.list_for_webhook(
        webhook_id=webhook_id,
        status=status,
        limit=limit,
        offset=offset,
    )

    return create_success_response(
        {
            "deliveries": [
                {
                    "id": d.id,
                    "event": d.event,
                    "status": d.status,
                    "attempt_count": d.attempt_count,
                    "response_status_code": d.response_status_code,
                    "duration_ms": d.duration_ms,
                    "error_message": d.error_message,
                    "created_at": d.created_at.isoformat(),
                    "delivered_at": d.delivered_at.isoformat() if d.delivered_at else None,
                }
                for d in deliveries
            ],
            "limit": limit,
            "offset": offset,
        },
        request_id=get_correlation_id(),
    )


@router.get("/{webhook_id}/stats", summary="Get webhook statistics")
async def get_webhook_stats(
    webhook_id: int,
    current_user: User = Depends(get_current_active_user),
    tenant: Tenant = Depends(get_current_tenant),
):
    """Get delivery statistics for a webhook."""
    webhook = await WebhookRepository.get_by_id(webhook_id, tenant_id=tenant.id)

    if not webhook:
        raise ApplicationException(
            status_code=404,
            detail="Webhook not found",
        )

    stats = await WebhookDeliveryRepository.get_delivery_stats(webhook_id)

    return create_success_response(
        {
            "webhook_id": webhook_id,
            "webhook_name": webhook.name,
            **stats,
        },
        request_id=get_correlation_id(),
    )
