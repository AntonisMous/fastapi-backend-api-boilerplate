# app/features/task_logs/v1/routes.py

from typing import Optional

from fastapi import APIRouter, Depends, Query, status

from app.core.context import get_correlation_id
from app.core.exceptions import ApplicationException
from app.dependencies.auth import get_current_active_user, get_current_tenant
from app.features.task_logs.model import TaskStatus
from app.features.task_logs.schemas import (
    TaskLogFilter,
    TaskPriority,
    TaskTriggerRequest,
    TaskTriggerResponse,
    TaskRevokeResponse,
)
from app.features.task_logs.service import TaskLogService
from app.features.task_logs.repository import TaskLogRepository
from app.features.tenants.model import Tenant
from app.features.users.model import User
from app.utils.pagination import PageParams
from app.utils.response import create_success_response

router = APIRouter()


# Available tasks that can be triggered manually
TRIGGERABLE_TASKS = {
    "sync_items_to_broker": "app.tasks.data_sync.sync_items_to_broker",
    "process_and_stream": "app.tasks.data_sync.process_and_stream",
    "cleanup_old_task_logs": "app.tasks.periodic.cleanup_old_task_logs",
    "generate_task_report": "app.tasks.periodic.generate_task_report",
}


@router.get("/", summary="List task logs")
async def list_task_logs(
    params: PageParams = Depends(),
    status: Optional[TaskStatus] = Query(None, description="Filter by status"),
    task_name: Optional[str] = Query(None, description="Filter by task name"),
    tenant: Tenant = Depends(get_current_tenant),
):
    """List all task logs with pagination and filtering."""
    filters = TaskLogFilter(
        status=status,
        task_name=task_name,
        tenant_id=tenant.id,
    )
    return await TaskLogService.list_task_logs(tenant, params, filters)


@router.get("/stats", summary="Get task statistics")
async def get_task_stats(
    tenant: Tenant = Depends(get_current_tenant),
):
    """Get task execution statistics for the current tenant."""
    stats = await TaskLogService.get_task_stats(tenant)
    return create_success_response(
        stats.model_dump(),
        request_id=get_correlation_id(),
    )


@router.get("/available", summary="List available tasks")
async def list_available_tasks(
    _: User = Depends(get_current_active_user),
):
    """List tasks that can be triggered manually."""
    return create_success_response(
        {
            "tasks": list(TRIGGERABLE_TASKS.keys()),
        },
        request_id=get_correlation_id(),
    )


@router.get("/{task_id}", summary="Get task log by ID")
async def get_task_log(
    task_id: str,
    tenant: Tenant = Depends(get_current_tenant),
):
    """Get a task log by its Celery task ID."""
    task_log = await TaskLogService.get_task_log(task_id, tenant)
    return create_success_response(task_log, request_id=get_correlation_id())


@router.get("/{task_id}/progress", summary="Get task progress")
async def get_task_progress(
    task_id: str,
    tenant: Tenant = Depends(get_current_tenant),
):
    """
    Get progress information for a running task.

    Returns:
    - current: Current progress count
    - total: Total items to process
    - percent: Progress percentage (0-100)
    - message: Optional progress message
    - status: Current task status
    """
    task_log = await TaskLogRepository.get_by_task_id(task_id)

    if not task_log:
        raise ApplicationException(
            status_code=404,
            detail=f"Task '{task_id}' not found",
        )

    # Check tenant access
    if task_log.tenant_id and task_log.tenant_id != tenant.id:
        raise ApplicationException(
            status_code=404,
            detail=f"Task '{task_id}' not found",
        )

    # Calculate progress percentage
    percent = None
    if task_log.progress_total > 0:
        percent = round((task_log.progress_current / task_log.progress_total) * 100, 2)

    return create_success_response(
        {
            "task_id": task_id,
            "status": task_log.status.value,
            "progress": {
                "current": task_log.progress_current,
                "total": task_log.progress_total,
                "percent": percent,
                "message": task_log.progress_message,
            },
            "is_complete": task_log.status in (
                TaskStatus.SUCCESS,
                TaskStatus.FAILURE,
                TaskStatus.REVOKED,
            ),
        },
        request_id=get_correlation_id(),
    )


@router.post("/trigger/{task_name}", summary="Trigger a task")
async def trigger_task(
    task_name: str,
    request: TaskTriggerRequest,
    tenant: Tenant = Depends(get_current_tenant),
    user: User = Depends(get_current_active_user),
):
    """
    Manually trigger a task execution.

    Priority levels:
    - high: Uses high_priority queue, processed first
    - normal: Uses default celery queue
    - low: Uses bulk queue, processed when workers are available

    Scheduling:
    - eta: Execute at specific UTC datetime
    - countdown: Execute after N seconds
    """
    from app.core.celery_app import celery_app

    if task_name not in TRIGGERABLE_TASKS:
        raise ApplicationException(
            status_code=400,
            detail=f"Task '{task_name}' is not available for manual triggering",
        )

    task_path = TRIGGERABLE_TASKS[task_name]

    # Prepare task arguments
    kwargs = {
        "tenant_id": request.tenant_id or tenant.id,
        **(request.payload or {}),
    }

    # Map priority to queue
    priority_queue_map = {
        TaskPriority.HIGH: "high_priority",
        TaskPriority.NORMAL: "celery",
        TaskPriority.LOW: "bulk",
    }
    queue = priority_queue_map.get(request.priority, "celery")

    # Build send_task options
    task_options = {
        "kwargs": kwargs,
        "queue": queue,
        "priority": 9 if request.priority == TaskPriority.HIGH else 5,
    }

    # Add scheduling options
    if request.eta:
        task_options["eta"] = request.eta
    elif request.countdown:
        task_options["countdown"] = request.countdown

    # Send task to Celery
    result = celery_app.send_task(task_path, **task_options)

    # Determine status based on scheduling
    task_status = "scheduled" if (request.eta or request.countdown) else "queued"

    return create_success_response(
        TaskTriggerResponse(
            task_id=result.id,
            task_name=task_name,
            status=task_status,
        ).model_dump(),
        request_id=get_correlation_id(),
    )


@router.post("/{task_id}/revoke", summary="Revoke/cancel a task")
async def revoke_task(
    task_id: str,
    terminate: bool = Query(False, description="Terminate task if running"),
    tenant: Tenant = Depends(get_current_tenant),
    user: User = Depends(get_current_active_user),
):
    """
    Revoke (cancel) a pending or running task.

    - For pending tasks: Removes the task from the queue
    - For running tasks: If terminate=True, sends SIGTERM to the worker process

    Args:
        task_id: The Celery task ID to revoke
        terminate: If True, forcefully terminate running tasks (default: False)
    """
    from app.core.celery_app import celery_app
    from datetime import datetime

    # Check if task exists and belongs to tenant
    task_log = await TaskLogRepository.get_by_task_id(task_id)

    if not task_log:
        raise ApplicationException(
            status_code=404,
            detail=f"Task '{task_id}' not found",
        )

    # Check tenant access
    if task_log.tenant_id and task_log.tenant_id != tenant.id:
        raise ApplicationException(
            status_code=404,
            detail=f"Task '{task_id}' not found",
        )

    # Check if task is already completed
    if task_log.status in (TaskStatus.SUCCESS, TaskStatus.FAILURE, TaskStatus.REVOKED):
        raise ApplicationException(
            status_code=400,
            detail=f"Task '{task_id}' is already {task_log.status.value} and cannot be revoked",
        )

    # Revoke the task in Celery
    celery_app.control.revoke(task_id, terminate=terminate, signal="SIGTERM")

    # Update task log status
    await TaskLogRepository.update_task_log(
        task_id=task_id,
        status=TaskStatus.REVOKED,
        error_message=f"Revoked by user {user.email}" + (" (terminated)" if terminate else ""),
        completed_at=datetime.utcnow(),
    )

    return create_success_response(
        TaskRevokeResponse(
            task_id=task_id,
            status="revoked",
            terminated=terminate,
            message=f"Task {task_id} has been revoked",
        ).model_dump(),
        request_id=get_correlation_id(),
    )


@router.post("/revoke-all", summary="Revoke all pending tasks")
async def revoke_all_pending_tasks(
    task_name: Optional[str] = Query(None, description="Filter by task name"),
    tenant: Tenant = Depends(get_current_tenant),
    user: User = Depends(get_current_active_user),
):
    """
    Revoke all pending tasks for the current tenant.

    Optionally filter by task name to revoke only specific task types.
    """
    from app.core.celery_app import celery_app
    from datetime import datetime

    # Get all pending/started tasks for tenant
    query = TaskLogRepository.list_task_logs(
        tenant=tenant,
        status=TaskStatus.PENDING,
        task_name=task_name,
    )
    pending_tasks = await query.all()

    # Also get started tasks
    started_query = TaskLogRepository.list_task_logs(
        tenant=tenant,
        status=TaskStatus.STARTED,
        task_name=task_name,
    )
    started_tasks = await started_query.all()

    all_tasks = pending_tasks + started_tasks
    revoked_count = 0

    for task_log in all_tasks:
        try:
            celery_app.control.revoke(task_log.task_id, terminate=False)
            await TaskLogRepository.update_task_log(
                task_id=task_log.task_id,
                status=TaskStatus.REVOKED,
                error_message=f"Bulk revoked by user {user.email}",
                completed_at=datetime.utcnow(),
            )
            revoked_count += 1
        except Exception as e:
            # Continue revoking other tasks even if one fails
            pass

    return create_success_response(
        {
            "revoked_count": revoked_count,
            "total_found": len(all_tasks),
            "task_name_filter": task_name,
        },
        request_id=get_correlation_id(),
    )
