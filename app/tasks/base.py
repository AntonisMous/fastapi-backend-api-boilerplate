# app/tasks/base.py
"""
Base task classes and decorators for Celery tasks.
"""

import asyncio
import functools
import random
import time
from datetime import datetime
from typing import Any, Callable, Optional, Tuple, Type

from celery import Task
from celery.exceptions import MaxRetriesExceededError, Retry

from app.core.custom_logger import get_logger
from app.core.db import get_db_config
from app.core.metrics import (
    record_task_started,
    record_task_completed,
    record_task_retry,
)
from app.features.task_logs.model import TaskStatus

logger = get_logger(__name__)

# Default retry exceptions - common transient errors
DEFAULT_RETRY_EXCEPTIONS: Tuple[Type[Exception], ...] = (
    ConnectionError,
    TimeoutError,
    OSError,
)


def broadcast_task_status(
    task_id: str,
    status: str,
    progress_current: int = 0,
    progress_total: int = 0,
    progress_message: Optional[str] = None,
    error_message: Optional[str] = None,
    result: Any = None,
) -> None:
    """
    Broadcast task status update via Redis pub/sub (synchronous).

    This is used internally by the logged_task decorator to notify
    WebSocket clients of task status changes.
    """
    from app.core.task_broadcaster import publish_task_update_sync

    try:
        publish_task_update_sync(
            task_id=task_id,
            status=status,
            progress_current=progress_current,
            progress_total=progress_total,
            progress_message=progress_message,
            error_message=error_message,
            result=result if isinstance(result, dict) else None,
        )
    except Exception as e:
        logger.warning(f"Failed to broadcast task status: {e}")


async def update_task_progress(
    task_id: str,
    current: int,
    total: int,
    message: Optional[str] = None,
) -> None:
    """
    Update task progress in the database and broadcast via WebSocket.

    Call this periodically from within long-running tasks to report progress.

    Args:
        task_id: The Celery task ID
        current: Current progress count
        total: Total items to process
        message: Optional progress message

    Example:
        @logged_task(celery_app)
        async def process_items(self, items: list):
            total = len(items)
            for i, item in enumerate(items):
                process(item)
                await update_task_progress(self.request.id, i + 1, total, f"Processing {item}")
    """
    from app.features.task_logs.repository import TaskLogRepository
    from app.core.task_broadcaster import publish_task_update_sync

    await TaskLogRepository.update_progress(
        task_id=task_id,
        current=current,
        total=total,
        message=message,
    )

    # Broadcast update to WebSocket clients (sync version for Celery compatibility)
    publish_task_update_sync(
        task_id=task_id,
        status="started",
        progress_current=current,
        progress_total=total,
        progress_message=message,
    )


def calculate_backoff(
    retry_count: int,
    base_delay: int = 60,
    max_delay: int = 3600,
    exponential_base: int = 2,
    jitter: bool = True,
) -> int:
    """
    Calculate exponential backoff delay with optional jitter.

    Args:
        retry_count: Current retry attempt number (0-indexed)
        base_delay: Base delay in seconds (default 60)
        max_delay: Maximum delay in seconds (default 3600 = 1 hour)
        exponential_base: Base for exponential calculation (default 2)
        jitter: Whether to add random jitter (default True)

    Returns:
        Delay in seconds
    """
    # Calculate exponential delay: base_delay * (exponential_base ^ retry_count)
    delay = base_delay * (exponential_base ** retry_count)

    # Cap at max_delay
    delay = min(delay, max_delay)

    # Add jitter (random value between 0 and delay/2) to prevent thundering herd
    if jitter:
        jitter_amount = random.uniform(0, delay * 0.5)
        delay = delay + jitter_amount

    return int(delay)


class DatabaseTask(Task):
    """
    Base Celery task class that manages Tortoise ORM connections.

    Ensures that database connections are properly initialized and cleaned up
    for each task execution in the Celery worker.
    """

    _db_initialized = False

    # Retry configuration (can be overridden per task)
    autoretry_for = DEFAULT_RETRY_EXCEPTIONS
    max_retries = 3
    retry_backoff = True
    retry_backoff_max = 3600  # 1 hour max
    retry_jitter = True

    def __init__(self):
        super().__init__()

    async def _init_db(self):
        """Initialize database connection for the task."""
        if not DatabaseTask._db_initialized:
            from tortoise import Tortoise
            await Tortoise.init(config=get_db_config())
            DatabaseTask._db_initialized = True
            logger.debug("Database initialized for task")

    async def _close_db(self):
        """Close database connection."""
        # Note: We don't close connections per task as Celery workers
        # are long-lived processes. Connections are managed at worker level.
        pass

    def run_async(self, coro):
        """
        Run an async coroutine in the task.

        Args:
            coro: The coroutine to run

        Returns:
            The result of the coroutine
        """
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            return loop.run_until_complete(coro)
        finally:
            loop.close()

    def on_retry(self, exc, task_id, args, kwargs, einfo):
        """Called when the task is retried."""
        logger.warning(
            f"Task {self.name} ({task_id}) retrying due to: {exc}. "
            f"Retry {self.request.retries}/{self.max_retries}"
        )
        super().on_retry(exc, task_id, args, kwargs, einfo)

    def on_failure(self, exc, task_id, args, kwargs, einfo):
        """Called when the task fails permanently."""
        logger.error(
            f"Task {self.name} ({task_id}) failed permanently after "
            f"{self.request.retries} retries: {exc}"
        )
        super().on_failure(exc, task_id, args, kwargs, einfo)


def logged_task(
    celery_app,
    name: Optional[str] = None,
    base: type = DatabaseTask,
    bind: bool = True,
    autoretry_for: Tuple[Type[Exception], ...] = DEFAULT_RETRY_EXCEPTIONS,
    max_retries: int = 3,
    retry_backoff: bool = True,
    retry_backoff_max: int = 3600,
    retry_jitter: bool = True,
    **task_options,
):
    """
    Decorator that creates a logged Celery task with retry support.

    Creates a TaskLog entry on task start and updates it on completion, retry, or failure.
    Supports exponential backoff with jitter for retries.

    Args:
        celery_app: The Celery app instance
        name: Optional task name (defaults to function name)
        base: Base task class to use
        bind: Whether to bind the task (default True)
        autoretry_for: Tuple of exception types to automatically retry
        max_retries: Maximum number of retry attempts
        retry_backoff: Whether to use exponential backoff
        retry_backoff_max: Maximum backoff delay in seconds
        retry_jitter: Whether to add jitter to backoff
        **task_options: Additional Celery task options

    Example:
        @logged_task(
            celery_app,
            name="my_task",
            autoretry_for=(ConnectionError, TimeoutError),
            max_retries=5,
            retry_backoff=True,
        )
        async def my_task(self, tenant_id: int, data: dict):
            # Task implementation
            return {"result": "success"}
    """
    def decorator(func: Callable):
        task_name = name or f"app.tasks.{func.__module__.split('.')[-1]}.{func.__name__}"

        @functools.wraps(func)
        def wrapper(self, *args, **kwargs):
            task_id = self.request.id
            tenant_id = kwargs.get("tenant_id")
            current_retry = self.request.retries or 0

            async def execute_task():
                from tortoise import Tortoise
                from app.features.task_logs.repository import TaskLogRepository

                # Start timing and record metrics
                start_time = time.time()
                record_task_started(task_name)

                # Initialize database
                if not Tortoise._inited:
                    await Tortoise.init(config=get_db_config())

                # Create or update task log entry
                existing_log = await TaskLogRepository.get_by_task_id(task_id)

                if not existing_log:
                    # First attempt - create log
                    try:
                        await TaskLogRepository.create_task_log(
                            task_id=task_id,
                            task_name=task_name,
                            payload=kwargs if kwargs else None,
                            tenant_id=tenant_id,
                        )
                    except Exception as e:
                        logger.warning(f"Failed to create task log: {e}")

                # Update status to STARTED
                try:
                    await TaskLogRepository.update_task_log(
                        task_id=task_id,
                        status=TaskStatus.STARTED,
                        started_at=datetime.utcnow(),
                        retry_count=current_retry,
                    )
                    # Broadcast STARTED status
                    broadcast_task_status(task_id, "started")
                except Exception as e:
                    logger.warning(f"Failed to update task log to STARTED: {e}")

                # Execute the task
                try:
                    if asyncio.iscoroutinefunction(func):
                        result = await func(self, *args, **kwargs)
                    else:
                        result = func(self, *args, **kwargs)

                    # Update status to SUCCESS
                    duration = time.time() - start_time
                    try:
                        await TaskLogRepository.update_task_log(
                            task_id=task_id,
                            status=TaskStatus.SUCCESS,
                            result=result if isinstance(result, dict) else {"result": result},
                            completed_at=datetime.utcnow(),
                            retry_count=current_retry,
                        )
                        # Broadcast SUCCESS status
                        broadcast_task_status(
                            task_id,
                            "success",
                            result=result if isinstance(result, dict) else {"result": result},
                        )
                        # Record success metrics
                        record_task_completed(task_name, "success", duration)
                    except Exception as e:
                        logger.warning(f"Failed to update task log to SUCCESS: {e}")

                    return result

                except autoretry_for as e:
                    # Retryable exception
                    if current_retry < max_retries:
                        # Update status to RETRY
                        try:
                            await TaskLogRepository.update_task_log(
                                task_id=task_id,
                                status=TaskStatus.RETRY,
                                error_message=f"Retry {current_retry + 1}/{max_retries}: {str(e)}",
                                retry_count=current_retry + 1,
                            )
                            # Broadcast RETRY status
                            broadcast_task_status(
                                task_id,
                                "retry",
                                error_message=f"Retry {current_retry + 1}/{max_retries}: {str(e)}",
                            )
                            # Record retry metric
                            record_task_retry(task_name)
                        except Exception as log_error:
                            logger.warning(f"Failed to update task log to RETRY: {log_error}")

                        # Calculate backoff delay
                        if retry_backoff:
                            delay = calculate_backoff(
                                retry_count=current_retry,
                                max_delay=retry_backoff_max,
                                jitter=retry_jitter,
                            )
                        else:
                            delay = 60  # Default 1 minute

                        logger.warning(
                            f"Task {task_name} failed with {type(e).__name__}: {e}. "
                            f"Retrying in {delay}s (attempt {current_retry + 1}/{max_retries})"
                        )

                        # Re-raise to trigger Celery retry
                        raise e
                    else:
                        # Max retries exceeded - mark as failure and add to DLQ
                        import traceback
                        error_msg = f"Max retries ({max_retries}) exceeded: {str(e)}"
                        tb = traceback.format_exc()
                        duration = time.time() - start_time

                        try:
                            await TaskLogRepository.update_task_log(
                                task_id=task_id,
                                status=TaskStatus.FAILURE,
                                error_message=error_msg,
                                completed_at=datetime.utcnow(),
                                retry_count=current_retry,
                            )
                            # Broadcast FAILURE status
                            broadcast_task_status(
                                task_id,
                                "failure",
                                error_message=error_msg,
                            )
                            # Record failure metrics
                            record_task_completed(task_name, "failure", duration)
                        except Exception as log_error:
                            logger.warning(f"Failed to update task log to FAILURE: {log_error}")

                        # Add to Dead Letter Queue
                        try:
                            from app.features.task_logs.dlq_repository import DLQRepository
                            # Get original queue from delivery info
                            delivery_info = getattr(self.request, 'delivery_info', {}) or {}
                            original_queue = delivery_info.get('routing_key', 'celery')
                            await DLQRepository.create_entry(
                                task_id=task_id,
                                task_name=task_name,
                                original_queue=original_queue,
                                payload=kwargs if kwargs else None,
                                error_message=error_msg,
                                exception_type=type(e).__name__,
                                exception_traceback=tb,
                                retry_count=current_retry,
                                tenant_id=tenant_id,
                            )
                            logger.info(f"Task {task_id} added to Dead Letter Queue")
                        except Exception as dlq_error:
                            logger.warning(f"Failed to add task to DLQ: {dlq_error}")

                        logger.error(f"Task {task_name} failed permanently: {e}")
                        raise

                except Exception as e:
                    # Non-retryable exception - mark as failure immediately and add to DLQ
                    import traceback
                    error_msg = str(e)
                    tb = traceback.format_exc()
                    duration = time.time() - start_time

                    try:
                        await TaskLogRepository.update_task_log(
                            task_id=task_id,
                            status=TaskStatus.FAILURE,
                            error_message=error_msg,
                            completed_at=datetime.utcnow(),
                            retry_count=current_retry,
                        )
                        # Broadcast FAILURE status
                        broadcast_task_status(
                            task_id,
                            "failure",
                            error_message=error_msg,
                        )
                        # Record failure metrics
                        record_task_completed(task_name, "failure", duration)
                    except Exception as log_error:
                        logger.warning(f"Failed to update task log to FAILURE: {log_error}")

                    # Add to Dead Letter Queue
                    try:
                        from app.features.task_logs.dlq_repository import DLQRepository
                        # Get original queue from delivery info
                        delivery_info = getattr(self.request, 'delivery_info', {}) or {}
                        original_queue = delivery_info.get('routing_key', 'celery')
                        await DLQRepository.create_entry(
                            task_id=task_id,
                            task_name=task_name,
                            original_queue=original_queue,
                            payload=kwargs if kwargs else None,
                            error_message=error_msg,
                            exception_type=type(e).__name__,
                            exception_traceback=tb,
                            retry_count=current_retry,
                            tenant_id=tenant_id,
                        )
                        logger.info(f"Task {task_id} added to Dead Letter Queue")
                    except Exception as dlq_error:
                        logger.warning(f"Failed to add task to DLQ: {dlq_error}")

                    logger.error(f"Task {task_name} failed: {e}")
                    raise

            # Run the async task
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                return loop.run_until_complete(execute_task())
            finally:
                loop.close()

        # Build task options with retry configuration
        final_options = {
            "autoretry_for": autoretry_for,
            "max_retries": max_retries,
            "retry_backoff": retry_backoff,
            "retry_backoff_max": retry_backoff_max,
            "retry_jitter": retry_jitter,
            **task_options,
        }

        # Register with Celery
        return celery_app.task(
            name=task_name,
            base=base,
            bind=bind,
            **final_options,
        )(wrapper)

    return decorator
