# app/core/celery_app.py
"""
Celery application configuration.
"""

from celery import Celery
from celery.schedules import crontab
from kombu import Exchange, Queue

from app.core.settings_factory import get_settings

settings = get_settings()

celery_app = Celery(
    "worker",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
)

# Define exchanges
default_exchange = Exchange("default", type="direct")
priority_exchange = Exchange("priority", type="direct")
dlq_exchange = Exchange("dlq", type="direct")

# Define queues with priorities and DLQ
celery_app.conf.task_queues = (
    # Default queue
    Queue(
        "celery",
        exchange=default_exchange,
        routing_key="celery",
        queue_arguments={
            "x-dead-letter-exchange": "dlq",
            "x-dead-letter-routing-key": "dlq.celery",
        },
    ),
    # Periodic tasks queue
    Queue(
        "periodic",
        exchange=default_exchange,
        routing_key="periodic",
        queue_arguments={
            "x-dead-letter-exchange": "dlq",
            "x-dead-letter-routing-key": "dlq.periodic",
        },
    ),
    # High priority queue
    Queue(
        "high_priority",
        exchange=priority_exchange,
        routing_key="high",
        queue_arguments={
            "x-max-priority": 10,
            "x-dead-letter-exchange": "dlq",
            "x-dead-letter-routing-key": "dlq.high_priority",
        },
    ),
    # Low priority / bulk queue
    Queue(
        "bulk",
        exchange=priority_exchange,
        routing_key="bulk",
        queue_arguments={
            "x-dead-letter-exchange": "dlq",
            "x-dead-letter-routing-key": "dlq.bulk",
        },
    ),
    # Dead letter queue - tasks that failed all retries
    Queue(
        "dlq",
        exchange=dlq_exchange,
        routing_key="dlq.#",
    ),
)

# Default queue and routing
celery_app.conf.task_default_queue = "celery"
celery_app.conf.task_default_exchange = "default"
celery_app.conf.task_default_routing_key = "celery"

# Task routing based on task name patterns
celery_app.conf.task_routes = {
    "app.tasks.periodic.*": {"queue": "periodic"},
    "app.tasks.data_sync.sync_items_to_broker": {"queue": "bulk"},
    "app.tasks.data_sync.process_and_stream": {"queue": "celery"},
    "app.tasks.data_sync.create_item_async": {"queue": "high_priority"},
}

# Configure Celery
celery_app.conf.update(
    # Serialization
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",

    # Timezone
    timezone="UTC",
    enable_utc=True,

    # Task settings
    task_track_started=True,
    task_time_limit=settings.celery_task_time_limit,
    task_soft_time_limit=settings.celery_task_time_limit - 30,
    task_acks_late=True,
    task_reject_on_worker_lost=True,

    # Retry settings (defaults, can be overridden per-task)
    task_default_retry_delay=60,  # 1 minute default
    task_max_retries=3,

    # Worker settings
    worker_concurrency=settings.celery_worker_concurrency,
    worker_prefetch_multiplier=1,

    # Result settings
    result_expires=3600,  # 1 hour

    # Eager mode for testing
    task_always_eager=settings.celery_task_always_eager,
    task_eager_propagates=True,

    # Broker connection retry on startup (Celery 6.0 compatibility)
    broker_connection_retry_on_startup=True,
)

# Beat schedule for periodic tasks
celery_app.conf.beat_schedule = {
    "cleanup-old-task-logs": {
        "task": "app.tasks.periodic.cleanup_old_task_logs",
        "schedule": crontab(minute=0),  # Every hour
        "options": {"queue": "periodic"},
    },
    "generate-task-report": {
        "task": "app.tasks.periodic.generate_task_report",
        "schedule": crontab(hour=0, minute=0),  # Daily at midnight
        "options": {"queue": "periodic"},
    },
    "execute-retention-policies": {
        "task": "app.tasks.periodic.execute_retention_policies",
        "schedule": crontab(hour=2, minute=0),  # Daily at 2 AM
        "options": {"queue": "periodic"},
    },
    "process-data-subject-requests": {
        "task": "app.tasks.periodic.process_data_subject_requests",
        "schedule": crontab(minute="*/30"),  # Every 30 minutes
        "options": {"queue": "periodic"},
    },
}

# Autodiscover tasks
celery_app.autodiscover_tasks(["app.tasks"])
