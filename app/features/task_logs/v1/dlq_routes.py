# app/features/task_logs/v1/dlq_routes.py
"""
Dead Letter Queue (DLQ) API endpoints.

Provides endpoints for viewing, retrying, and discarding failed tasks
from the Dead Letter Queue.
"""

from typing import Optional

from fastapi import APIRouter, Depends, Query

from app.core.context import get_correlation_id
from app.core.exceptions import ApplicationException
from app.dependencies.auth import get_current_active_user, get_current_tenant
from app.features.task_logs.dlq_model import DLQStatus
from app.features.task_logs.dlq_repository import DLQRepository
from app.features.task_logs.dlq_schemas import (
    DLQBulkRequest,
    DLQBulkRetryResponse,
    DLQBulkDiscardResponse,
    DLQDiscardResponse,
    DLQEntryBrief,
    DLQEntryOut,
    DLQRetryRequest,
    DLQRetryResponse,
    DLQStats,
)
from app.features.task_logs.v1.routes import TRIGGERABLE_TASKS
from app.features.tenants.model import Tenant
from app.features.users.model import User
from app.utils.pagination import PageParams
from app.utils.response import create_success_response, create_paginated_response

router = APIRouter()


@router.get("/", summary="List DLQ entries")
async def list_dlq_entries(
    params: PageParams = Depends(),
    status: Optional[DLQStatus] = Query(None, description="Filter by status"),
    task_name: Optional[str] = Query(None, description="Filter by task name"),
    tenant: Tenant = Depends(get_current_tenant),
):
    """
    List all Dead Letter Queue entries with pagination and filtering.

    Failed tasks that exhausted all retries are stored in the DLQ for
    manual inspection and potential retry.
    """
    query = DLQRepository.list_entries(
        tenant=tenant,
        status=status,
        task_name=task_name,
    )

    total = await query.count()
    entries = await query.offset(params.offset).limit(params.limit).all()

    return create_paginated_response(
        items=[DLQEntryBrief.model_validate(e).model_dump() for e in entries],
        total=total,
        page=params.page,
        page_size=params.limit,
        request_id=get_correlation_id(),
    )


@router.get("/stats", summary="Get DLQ statistics")
async def get_dlq_stats(
    tenant: Tenant = Depends(get_current_tenant),
):
    """Get Dead Letter Queue statistics."""
    stats = await DLQRepository.get_stats(tenant)
    return create_success_response(
        DLQStats(**stats).model_dump(),
        request_id=get_correlation_id(),
    )


@router.get("/{entry_id}", summary="Get DLQ entry details")
async def get_dlq_entry(
    entry_id: int,
    tenant: Tenant = Depends(get_current_tenant),
):
    """Get detailed information about a DLQ entry."""
    entry = await DLQRepository.get_by_id(entry_id)

    if not entry:
        raise ApplicationException(
            status_code=404,
            detail=f"DLQ entry {entry_id} not found",
        )

    # Check tenant access
    if entry.tenant_id and entry.tenant_id != tenant.id:
        raise ApplicationException(
            status_code=404,
            detail=f"DLQ entry {entry_id} not found",
        )

    return create_success_response(
        DLQEntryOut.model_validate(entry).model_dump(),
        request_id=get_correlation_id(),
    )


@router.post("/{entry_id}/retry", summary="Retry a DLQ entry")
async def retry_dlq_entry(
    entry_id: int,
    request: DLQRetryRequest,
    tenant: Tenant = Depends(get_current_tenant),
    user: User = Depends(get_current_active_user),
):
    """
    Retry a failed task from the Dead Letter Queue.

    Creates a new task with the original payload and marks the DLQ entry
    as retried. The new task will be queued based on the specified priority.
    """
    from app.core.celery_app import celery_app

    entry = await DLQRepository.get_by_id(entry_id)

    if not entry:
        raise ApplicationException(
            status_code=404,
            detail=f"DLQ entry {entry_id} not found",
        )

    # Check tenant access
    if entry.tenant_id and entry.tenant_id != tenant.id:
        raise ApplicationException(
            status_code=404,
            detail=f"DLQ entry {entry_id} not found",
        )

    # Check if already processed
    if entry.status != DLQStatus.PENDING:
        raise ApplicationException(
            status_code=400,
            detail=f"DLQ entry {entry_id} has already been {entry.status.value}",
        )

    # Map priority to queue
    priority_queue_map = {
        "high": "high_priority",
        "normal": "celery",
        "low": "bulk",
    }
    queue = priority_queue_map.get(request.priority, "celery")

    # Prepare task options
    task_options = {
        "kwargs": entry.payload or {},
        "queue": queue,
    }

    if request.delay_seconds:
        task_options["countdown"] = request.delay_seconds

    # Send the task
    result = celery_app.send_task(entry.task_name, **task_options)

    # Mark entry as retried
    await DLQRepository.mark_as_retried(entry_id, new_task_id=result.id)

    return create_success_response(
        DLQRetryResponse(
            entry_id=entry_id,
            new_task_id=result.id,
            status="retried",
            message=f"Task re-queued with ID {result.id}",
        ).model_dump(),
        request_id=get_correlation_id(),
    )


@router.post("/{entry_id}/discard", summary="Discard a DLQ entry")
async def discard_dlq_entry(
    entry_id: int,
    tenant: Tenant = Depends(get_current_tenant),
    user: User = Depends(get_current_active_user),
):
    """
    Permanently discard a DLQ entry.

    Marks the entry as discarded and records who discarded it.
    The entry remains in the database for audit purposes.
    """
    entry = await DLQRepository.get_by_id(entry_id)

    if not entry:
        raise ApplicationException(
            status_code=404,
            detail=f"DLQ entry {entry_id} not found",
        )

    # Check tenant access
    if entry.tenant_id and entry.tenant_id != tenant.id:
        raise ApplicationException(
            status_code=404,
            detail=f"DLQ entry {entry_id} not found",
        )

    # Check if already discarded
    if entry.status == DLQStatus.DISCARDED:
        raise ApplicationException(
            status_code=400,
            detail=f"DLQ entry {entry_id} has already been discarded",
        )

    await DLQRepository.mark_as_discarded(entry_id, discarded_by=user.email)

    return create_success_response(
        DLQDiscardResponse(
            entry_id=entry_id,
            status="discarded",
            message=f"DLQ entry {entry_id} has been discarded",
        ).model_dump(),
        request_id=get_correlation_id(),
    )


@router.delete("/{entry_id}", summary="Delete a DLQ entry")
async def delete_dlq_entry(
    entry_id: int,
    tenant: Tenant = Depends(get_current_tenant),
    user: User = Depends(get_current_active_user),
):
    """
    Permanently delete a DLQ entry from the database.

    Unlike discard, this completely removes the entry with no audit trail.
    Use with caution.
    """
    entry = await DLQRepository.get_by_id(entry_id)

    if not entry:
        raise ApplicationException(
            status_code=404,
            detail=f"DLQ entry {entry_id} not found",
        )

    # Check tenant access
    if entry.tenant_id and entry.tenant_id != tenant.id:
        raise ApplicationException(
            status_code=404,
            detail=f"DLQ entry {entry_id} not found",
        )

    await DLQRepository.delete_entry(entry_id)

    return create_success_response(
        {"message": f"DLQ entry {entry_id} has been deleted"},
        request_id=get_correlation_id(),
    )


@router.post("/bulk/retry", summary="Bulk retry DLQ entries")
async def bulk_retry_dlq_entries(
    request: DLQBulkRequest,
    tenant: Tenant = Depends(get_current_tenant),
    user: User = Depends(get_current_active_user),
):
    """
    Retry multiple DLQ entries at once.

    All entries are retried with normal priority to the default queue.
    """
    from app.core.celery_app import celery_app

    new_task_ids = []
    results = {"retried": 0, "failed": 0, "not_found": 0}

    for entry_id in request.entry_ids:
        entry = await DLQRepository.get_by_id(entry_id)

        if not entry:
            results["not_found"] += 1
            continue

        # Check tenant access
        if entry.tenant_id and entry.tenant_id != tenant.id:
            results["not_found"] += 1
            continue

        if entry.status != DLQStatus.PENDING:
            results["failed"] += 1
            continue

        try:
            # Send the task
            result = celery_app.send_task(
                entry.task_name,
                kwargs=entry.payload or {},
                queue="celery",
            )

            # Mark as retried
            await DLQRepository.mark_as_retried(entry_id, new_task_id=result.id)
            new_task_ids.append(result.id)
            results["retried"] += 1
        except Exception:
            results["failed"] += 1

    return create_success_response(
        DLQBulkRetryResponse(
            retried=results["retried"],
            failed=results["failed"],
            not_found=results["not_found"],
            new_task_ids=new_task_ids,
        ).model_dump(),
        request_id=get_correlation_id(),
    )


@router.post("/bulk/discard", summary="Bulk discard DLQ entries")
async def bulk_discard_dlq_entries(
    request: DLQBulkRequest,
    tenant: Tenant = Depends(get_current_tenant),
    user: User = Depends(get_current_active_user),
):
    """
    Discard multiple DLQ entries at once.
    """
    results = {"discarded": 0, "failed": 0, "not_found": 0}

    for entry_id in request.entry_ids:
        entry = await DLQRepository.get_by_id(entry_id)

        if not entry:
            results["not_found"] += 1
            continue

        # Check tenant access
        if entry.tenant_id and entry.tenant_id != tenant.id:
            results["not_found"] += 1
            continue

        if entry.status == DLQStatus.DISCARDED:
            results["failed"] += 1
            continue

        try:
            await DLQRepository.mark_as_discarded(entry_id, discarded_by=user.email)
            results["discarded"] += 1
        except Exception:
            results["failed"] += 1

    return create_success_response(
        DLQBulkDiscardResponse(
            discarded=results["discarded"],
            failed=results["failed"],
            not_found=results["not_found"],
        ).model_dump(),
        request_id=get_correlation_id(),
    )
