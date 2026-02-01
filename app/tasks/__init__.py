# app/tasks/__init__.py
"""
Celery tasks module.

This module contains all Celery tasks for the application.
Tasks are automatically discovered by Celery through the celery_app configuration.
"""

from app.tasks.base import (
    DatabaseTask,
    logged_task,
    update_task_progress,
    calculate_backoff,
    DEFAULT_RETRY_EXCEPTIONS,
)
from app.tasks.periodic import cleanup_old_task_logs, generate_task_report
from app.tasks.data_sync import sync_items_to_broker, process_and_stream
from app.tasks.workflows import (
    # Pipeline tasks
    extract_data,
    transform_data,
    load_data,
    process_batch,
    aggregate_results,
    notify_completion,
    # Workflow builders
    build_etl_pipeline,
    build_parallel_processing,
    build_fanout_workflow,
    build_conditional_workflow,
    # Execution functions
    execute_etl_pipeline,
    execute_parallel_processing,
    execute_fanout,
    # Utilities
    get_workflow_status,
    revoke_workflow,
)

__all__ = [
    "DatabaseTask",
    "logged_task",
    "update_task_progress",
    "calculate_backoff",
    "DEFAULT_RETRY_EXCEPTIONS",
    "cleanup_old_task_logs",
    "generate_task_report",
    "sync_items_to_broker",
    "process_and_stream",
    # Workflow tasks
    "extract_data",
    "transform_data",
    "load_data",
    "process_batch",
    "aggregate_results",
    "notify_completion",
    # Workflow builders
    "build_etl_pipeline",
    "build_parallel_processing",
    "build_fanout_workflow",
    "build_conditional_workflow",
    # Execution functions
    "execute_etl_pipeline",
    "execute_parallel_processing",
    "execute_fanout",
    # Utilities
    "get_workflow_status",
    "revoke_workflow",
]
