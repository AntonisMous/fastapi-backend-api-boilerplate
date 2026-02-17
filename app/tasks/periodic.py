# app/tasks/periodic.py
"""
Periodic tasks scheduled by Celery Beat.
"""

from datetime import datetime, timedelta
from typing import Dict, Any

from app.core.celery_app import celery_app
from app.core.custom_logger import get_logger
from app.tasks.base import logged_task

logger = get_logger(__name__)


@logged_task(
    celery_app,
    name="app.tasks.periodic.cleanup_old_task_logs",
    max_retries=3,
    default_retry_delay=60,
)
async def cleanup_old_task_logs(self, days: int = 30, **kwargs) -> Dict[str, Any]:
    """
    Clean up task logs older than specified days.

    This task runs hourly and removes old task logs to prevent
    database bloat.

    Args:
        days: Number of days to keep logs (default 30)

    Returns:
        Dictionary with deletion count
    """
    from app.features.task_logs.repository import TaskLogRepository

    logger.info(f"Cleaning up task logs older than {days} days...")

    deleted_count = await TaskLogRepository.delete_old_logs(days=days)

    logger.info(f"Deleted {deleted_count} old task logs")

    return {
        "deleted_count": deleted_count,
        "days_threshold": days,
        "cleanup_time": datetime.utcnow().isoformat(),
    }


@logged_task(
    celery_app,
    name="app.tasks.periodic.generate_task_report",
    max_retries=3,
    default_retry_delay=60,
)
async def generate_task_report(self, **kwargs) -> Dict[str, Any]:
    """
    Generate a daily task execution report.

    Collects statistics about task executions from the last 24 hours
    and can optionally publish to message brokers.

    Returns:
        Dictionary with report data
    """
    from app.features.task_logs.model import TaskLog, TaskStatus
    from app.messaging import message_broker, Message
    from app.core.settings_factory import get_settings

    settings = get_settings()
    yesterday = datetime.utcnow() - timedelta(days=1)

    logger.info("Generating daily task report...")

    # Get counts for the last 24 hours
    total = await TaskLog.filter(created_at__gte=yesterday).count()
    success = await TaskLog.filter(
        created_at__gte=yesterday,
        status=TaskStatus.SUCCESS,
    ).count()
    failure = await TaskLog.filter(
        created_at__gte=yesterday,
        status=TaskStatus.FAILURE,
    ).count()
    pending = await TaskLog.filter(
        created_at__gte=yesterday,
        status=TaskStatus.PENDING,
    ).count()

    # Calculate success rate
    success_rate = (success / total * 100) if total > 0 else 0

    report = {
        "report_date": datetime.utcnow().isoformat(),
        "period_start": yesterday.isoformat(),
        "period_end": datetime.utcnow().isoformat(),
        "total_tasks": total,
        "successful_tasks": success,
        "failed_tasks": failure,
        "pending_tasks": pending,
        "success_rate_percent": round(success_rate, 2),
    }

    logger.info(f"Task report: {total} total, {success} success, {failure} failure")

    # Publish report to message brokers if enabled
    if settings.rabbitmq_enabled or settings.kafka_enabled:
        message = Message(
            topic="app.events.task.report",
            payload=report,
        )
        await message_broker.publish(message)
        logger.info("Published task report to message broker")

    return report


@logged_task(
    celery_app,
    name="app.tasks.periodic.execute_retention_policies",
    max_retries=3,
    default_retry_delay=300,
)
async def execute_retention_policies(self, tenant_id: int = None, **kwargs) -> Dict[str, Any]:
    """
    Execute data retention policies.

    Runs all active retention policies to delete/anonymize/archive
    data that has exceeded its retention period.

    This task runs daily and is essential for GDPR compliance.

    Args:
        tenant_id: Optional tenant ID to filter policies

    Returns:
        Dictionary with execution results
    """
    from app.features.privacy.retention_service import RetentionService

    logger.info("Executing data retention policies...")

    results = await RetentionService.execute_all_policies(tenant_id=tenant_id)

    logger.info(
        f"Retention execution complete: {results['succeeded']}/{results['executed']} "
        f"policies succeeded, {results['total_records_processed']} records processed"
    )

    return results


@logged_task(
    celery_app,
    name="app.tasks.periodic.process_data_subject_requests",
    max_retries=3,
    default_retry_delay=60,
)
async def process_data_subject_requests(self, **kwargs) -> Dict[str, Any]:
    """
    Process pending data subject requests (export/deletion).

    Automatically processes GDPR requests that are pending.
    This helps meet the 30-day response requirement.

    Returns:
        Dictionary with processing results
    """
    from app.features.privacy.model import (
        DataSubjectRequest,
        DataRequestStatus,
        DataRequestType,
    )
    from app.features.privacy.data_export_service import DataExportService
    from app.features.privacy.data_deletion_service import DataDeletionService

    logger.info("Processing pending data subject requests...")

    # Get pending requests
    pending_requests = await DataSubjectRequest.filter(
        status=DataRequestStatus.PENDING,
    ).order_by("created_at").limit(10)  # Process 10 at a time

    results = {
        "processed": 0,
        "exports": 0,
        "deletions": 0,
        "failed": 0,
        "errors": [],
    }

    for request in pending_requests:
        try:
            if request.request_type == DataRequestType.EXPORT:
                await DataExportService.process_export_request(request.id)
                results["exports"] += 1
            elif request.request_type == DataRequestType.DELETION:
                await DataDeletionService.process_deletion_request(request.id)
                results["deletions"] += 1

            results["processed"] += 1
            logger.info(f"Processed data request {request.id}")

        except Exception as e:
            logger.error(f"Failed to process request {request.id}: {e}")
            results["failed"] += 1
            results["errors"].append({
                "request_id": request.id,
                "error": str(e),
            })

    logger.info(
        f"Data subject requests: {results['processed']} processed, "
        f"{results['failed']} failed"
    )

    return results
