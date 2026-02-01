# app/features/task_logs/repository.py

from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from tortoise.expressions import Q
from tortoise.functions import Avg, Count
from tortoise.queryset import QuerySet

from app.features.task_logs.model import TaskLog, TaskStatus
from app.features.tenants.model import Tenant


class TaskLogRepository:
    """Repository for TaskLog data access."""

    @staticmethod
    async def create_task_log(
        task_id: str,
        task_name: str,
        payload: Optional[Dict[str, Any]] = None,
        tenant_id: Optional[int] = None,
    ) -> TaskLog:
        """Create a new task log entry."""
        return await TaskLog.create(
            task_id=task_id,
            task_name=task_name,
            payload=payload,
            tenant_id=tenant_id,
            status=TaskStatus.PENDING,
        )

    @staticmethod
    async def update_task_log(
        task_id: str,
        status: Optional[TaskStatus] = None,
        result: Optional[Dict[str, Any]] = None,
        error_message: Optional[str] = None,
        started_at: Optional[datetime] = None,
        completed_at: Optional[datetime] = None,
        scheduled_at: Optional[datetime] = None,
        retry_count: Optional[int] = None,
        progress_current: Optional[int] = None,
        progress_total: Optional[int] = None,
        progress_message: Optional[str] = None,
    ) -> Optional[TaskLog]:
        """Update a task log entry."""
        task_log = await TaskLog.get_or_none(task_id=task_id)
        if not task_log:
            return None

        if status is not None:
            task_log.status = status
        if result is not None:
            task_log.result = result
        if error_message is not None:
            task_log.error_message = error_message
        if started_at is not None:
            task_log.started_at = started_at
        if completed_at is not None:
            task_log.completed_at = completed_at
        if scheduled_at is not None:
            task_log.scheduled_at = scheduled_at
        if retry_count is not None:
            task_log.retry_count = retry_count
        if progress_current is not None:
            task_log.progress_current = progress_current
        if progress_total is not None:
            task_log.progress_total = progress_total
        if progress_message is not None:
            task_log.progress_message = progress_message

        await task_log.save()
        return task_log

    @staticmethod
    async def update_progress(
        task_id: str,
        current: int,
        total: int,
        message: Optional[str] = None,
    ) -> Optional[TaskLog]:
        """Update task progress."""
        return await TaskLogRepository.update_task_log(
            task_id=task_id,
            progress_current=current,
            progress_total=total,
            progress_message=message,
        )

    @staticmethod
    async def get_by_task_id(task_id: str) -> Optional[TaskLog]:
        """Get a task log by its Celery task ID."""
        return await TaskLog.get_or_none(task_id=task_id)

    @staticmethod
    async def get_by_id(log_id: int, tenant: Optional[Tenant] = None) -> Optional[TaskLog]:
        """Get a task log by its database ID, optionally scoped to tenant."""
        filters = {"id": log_id}
        if tenant:
            filters["tenant_id"] = tenant.id
        return await TaskLog.get_or_none(**filters)

    @staticmethod
    def list_task_logs(
        tenant: Optional[Tenant] = None,
        status: Optional[TaskStatus] = None,
        task_name: Optional[str] = None,
        created_after: Optional[datetime] = None,
        created_before: Optional[datetime] = None,
    ) -> QuerySet[TaskLog]:
        """List task logs with filters."""
        query = TaskLog.all()

        if tenant:
            query = query.filter(tenant_id=tenant.id)
        if status:
            query = query.filter(status=status)
        if task_name:
            query = query.filter(task_name__icontains=task_name)
        if created_after:
            query = query.filter(created_at__gte=created_after)
        if created_before:
            query = query.filter(created_at__lte=created_before)

        return query.order_by("-created_at")

    @staticmethod
    async def get_task_stats(tenant: Optional[Tenant] = None) -> Dict[str, Any]:
        """Get overall task statistics."""
        base_query = TaskLog.all()
        if tenant:
            base_query = base_query.filter(tenant_id=tenant.id)

        # Get counts by status
        total = await base_query.count()
        pending = await base_query.filter(status=TaskStatus.PENDING).count()
        started = await base_query.filter(status=TaskStatus.STARTED).count()
        success = await base_query.filter(status=TaskStatus.SUCCESS).count()
        failure = await base_query.filter(status=TaskStatus.FAILURE).count()
        retry = await base_query.filter(status=TaskStatus.RETRY).count()
        revoked = await base_query.filter(status=TaskStatus.REVOKED).count()

        # Calculate average duration for completed tasks
        completed_tasks = await base_query.filter(
            status=TaskStatus.SUCCESS,
            started_at__isnull=False,
            completed_at__isnull=False,
        ).all()

        avg_duration = None
        if completed_tasks:
            durations = [
                (t.completed_at - t.started_at).total_seconds()
                for t in completed_tasks
            ]
            avg_duration = sum(durations) / len(durations)

        return {
            "total_tasks": total,
            "pending_tasks": pending,
            "started_tasks": started,
            "success_tasks": success,
            "failure_tasks": failure,
            "retry_tasks": retry,
            "revoked_tasks": revoked,
            "avg_duration_seconds": avg_duration,
        }

    @staticmethod
    async def get_stats_by_task_name(tenant: Optional[Tenant] = None) -> List[Dict[str, Any]]:
        """Get task statistics grouped by task name."""
        base_query = TaskLog.all()
        if tenant:
            base_query = base_query.filter(tenant_id=tenant.id)

        # Get unique task names
        task_names = await base_query.distinct().values_list("task_name", flat=True)

        stats = []
        for task_name in task_names:
            task_query = base_query.filter(task_name=task_name)
            total = await task_query.count()
            success = await task_query.filter(status=TaskStatus.SUCCESS).count()
            failure = await task_query.filter(status=TaskStatus.FAILURE).count()

            # Calculate average duration
            completed_tasks = await task_query.filter(
                status=TaskStatus.SUCCESS,
                started_at__isnull=False,
                completed_at__isnull=False,
            ).all()

            avg_duration = None
            if completed_tasks:
                durations = [
                    (t.completed_at - t.started_at).total_seconds()
                    for t in completed_tasks
                ]
                avg_duration = sum(durations) / len(durations)

            stats.append({
                "task_name": task_name,
                "total": total,
                "success": success,
                "failure": failure,
                "avg_duration_seconds": avg_duration,
            })

        return stats

    @staticmethod
    async def delete_old_logs(days: int = 30) -> int:
        """Delete task logs older than specified days."""
        cutoff_date = datetime.utcnow() - timedelta(days=days)
        deleted = await TaskLog.filter(created_at__lt=cutoff_date).delete()
        return deleted
