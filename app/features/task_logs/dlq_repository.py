# app/features/task_logs/dlq_repository.py
"""
Repository for Dead Letter Queue data access.
"""

from datetime import datetime
from typing import Any, Dict, List, Optional

from tortoise.queryset import QuerySet

from app.features.task_logs.dlq_model import DeadLetterEntry, DLQStatus
from app.features.tenants.model import Tenant


class DLQRepository:
    """Repository for DeadLetterEntry data access."""

    @staticmethod
    async def create_entry(
        task_id: str,
        task_name: str,
        original_queue: str,
        payload: Optional[Dict[str, Any]] = None,
        error_message: Optional[str] = None,
        exception_type: Optional[str] = None,
        exception_traceback: Optional[str] = None,
        retry_count: int = 0,
        tenant_id: Optional[int] = None,
    ) -> DeadLetterEntry:
        """Create a new DLQ entry."""
        return await DeadLetterEntry.create(
            task_id=task_id,
            task_name=task_name,
            original_queue=original_queue,
            payload=payload,
            error_message=error_message,
            exception_type=exception_type,
            exception_traceback=exception_traceback,
            retry_count=retry_count,
            tenant_id=tenant_id,
            status=DLQStatus.PENDING,
        )

    @staticmethod
    async def get_by_id(entry_id: int) -> Optional[DeadLetterEntry]:
        """Get a DLQ entry by its database ID."""
        return await DeadLetterEntry.get_or_none(id=entry_id)

    @staticmethod
    async def get_by_task_id(task_id: str) -> Optional[DeadLetterEntry]:
        """Get a DLQ entry by its Celery task ID."""
        return await DeadLetterEntry.get_or_none(task_id=task_id)

    @staticmethod
    def list_entries(
        tenant: Optional[Tenant] = None,
        status: Optional[DLQStatus] = None,
        task_name: Optional[str] = None,
    ) -> QuerySet[DeadLetterEntry]:
        """List DLQ entries with filters."""
        query = DeadLetterEntry.all()

        if tenant:
            query = query.filter(tenant_id=tenant.id)
        if status:
            query = query.filter(status=status)
        if task_name:
            query = query.filter(task_name__icontains=task_name)

        return query.order_by("-created_at")

    @staticmethod
    async def mark_as_retried(
        entry_id: int,
        new_task_id: Optional[str] = None,
    ) -> Optional[DeadLetterEntry]:
        """Mark a DLQ entry as retried."""
        entry = await DeadLetterEntry.get_or_none(id=entry_id)
        if not entry:
            return None

        entry.status = DLQStatus.RETRIED
        entry.retried_at = datetime.utcnow()
        entry.retry_count += 1
        await entry.save()
        return entry

    @staticmethod
    async def mark_as_discarded(
        entry_id: int,
        discarded_by: str,
    ) -> Optional[DeadLetterEntry]:
        """Mark a DLQ entry as permanently discarded."""
        entry = await DeadLetterEntry.get_or_none(id=entry_id)
        if not entry:
            return None

        entry.status = DLQStatus.DISCARDED
        entry.discarded_at = datetime.utcnow()
        entry.discarded_by = discarded_by
        await entry.save()
        return entry

    @staticmethod
    async def delete_entry(entry_id: int) -> bool:
        """Permanently delete a DLQ entry."""
        deleted = await DeadLetterEntry.filter(id=entry_id).delete()
        return deleted > 0

    @staticmethod
    async def get_stats(tenant: Optional[Tenant] = None) -> Dict[str, Any]:
        """Get DLQ statistics."""
        base_query = DeadLetterEntry.all()
        if tenant:
            base_query = base_query.filter(tenant_id=tenant.id)

        total = await base_query.count()
        pending = await base_query.filter(status=DLQStatus.PENDING).count()
        retried = await base_query.filter(status=DLQStatus.RETRIED).count()
        discarded = await base_query.filter(status=DLQStatus.DISCARDED).count()

        # Get task name breakdown for pending entries
        pending_entries = await base_query.filter(
            status=DLQStatus.PENDING
        ).values_list("task_name", flat=True)

        task_counts = {}
        for task_name in pending_entries:
            task_counts[task_name] = task_counts.get(task_name, 0) + 1

        return {
            "total": total,
            "pending": pending,
            "retried": retried,
            "discarded": discarded,
            "pending_by_task": task_counts,
        }

    @staticmethod
    async def cleanup_old_entries(days: int = 90) -> int:
        """Delete DLQ entries older than specified days."""
        from datetime import timedelta
        cutoff_date = datetime.utcnow() - timedelta(days=days)
        deleted = await DeadLetterEntry.filter(created_at__lt=cutoff_date).delete()
        return deleted

    @staticmethod
    async def bulk_retry(
        entry_ids: List[int],
    ) -> Dict[str, Any]:
        """Bulk retry multiple DLQ entries."""
        results = {"retried": 0, "failed": 0, "not_found": 0}

        for entry_id in entry_ids:
            entry = await DeadLetterEntry.get_or_none(id=entry_id)
            if not entry:
                results["not_found"] += 1
                continue

            if entry.status != DLQStatus.PENDING:
                results["failed"] += 1
                continue

            entry.status = DLQStatus.RETRIED
            entry.retried_at = datetime.utcnow()
            entry.retry_count += 1
            await entry.save()
            results["retried"] += 1

        return results

    @staticmethod
    async def bulk_discard(
        entry_ids: List[int],
        discarded_by: str,
    ) -> Dict[str, Any]:
        """Bulk discard multiple DLQ entries."""
        results = {"discarded": 0, "failed": 0, "not_found": 0}

        for entry_id in entry_ids:
            entry = await DeadLetterEntry.get_or_none(id=entry_id)
            if not entry:
                results["not_found"] += 1
                continue

            if entry.status == DLQStatus.DISCARDED:
                results["failed"] += 1
                continue

            entry.status = DLQStatus.DISCARDED
            entry.discarded_at = datetime.utcnow()
            entry.discarded_by = discarded_by
            await entry.save()
            results["discarded"] += 1

        return results
