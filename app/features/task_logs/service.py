# app/features/task_logs/service.py

from typing import Optional

from app.core.context import get_correlation_id
from app.core.exceptions import ResourceNotFoundException
from app.features.task_logs.model import TaskStatus
from app.features.task_logs.repository import TaskLogRepository
from app.features.task_logs.schemas import (
    TaskLogFilter,
    TaskLogOut,
    TaskStatsByName,
    TaskStats,
    TaskStatsResponse,
)
from app.features.tenants.model import Tenant
from app.utils.pagination import PageParams, paginate
from app.utils.response import create_paginated_response


class TaskLogService:
    """Service layer for task log operations."""

    @staticmethod
    async def list_task_logs(
        tenant: Optional[Tenant],
        params: PageParams,
        filters: Optional[TaskLogFilter] = None,
    ):
        """List task logs with pagination and filters."""
        query = TaskLogRepository.list_task_logs(
            tenant=tenant,
            status=filters.status if filters else None,
            task_name=filters.task_name if filters else None,
            created_after=filters.created_after if filters else None,
            created_before=filters.created_before if filters else None,
        )

        page = await paginate(query, params, schema_class=TaskLogOut)
        return create_paginated_response(page, request_id=get_correlation_id())

    @staticmethod
    async def get_task_log(
        task_id: str,
        tenant: Optional[Tenant] = None,
    ) -> dict:
        """Get a task log by its Celery task ID."""
        task_log = await TaskLogRepository.get_by_task_id(task_id)

        if not task_log:
            raise ResourceNotFoundException("TaskLog", task_id)

        # Check tenant access if provided
        if tenant and task_log.tenant_id and task_log.tenant_id != tenant.id:
            raise ResourceNotFoundException("TaskLog", task_id)

        return TaskLogOut.model_validate(task_log).model_dump()

    @staticmethod
    async def get_task_log_by_id(
        log_id: int,
        tenant: Optional[Tenant] = None,
    ) -> dict:
        """Get a task log by its database ID."""
        task_log = await TaskLogRepository.get_by_id(log_id, tenant)

        if not task_log:
            raise ResourceNotFoundException("TaskLog", str(log_id))

        return TaskLogOut.model_validate(task_log).model_dump()

    @staticmethod
    async def get_task_stats(tenant: Optional[Tenant] = None) -> TaskStatsResponse:
        """Get task execution statistics."""
        overall_stats = await TaskLogRepository.get_task_stats(tenant)
        by_name_stats = await TaskLogRepository.get_stats_by_task_name(tenant)

        return TaskStatsResponse(
            overall=TaskStats(**overall_stats),
            by_task_name=[TaskStatsByName(**s) for s in by_name_stats],
        )
