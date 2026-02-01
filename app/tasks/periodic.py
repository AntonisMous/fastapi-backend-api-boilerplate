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
