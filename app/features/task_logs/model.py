# app/features/task_logs/model.py

from enum import Enum

from tortoise import fields
from tortoise.models import Model


class TaskStatus(str, Enum):
    """Task execution status."""
    PENDING = "pending"
    STARTED = "started"
    SUCCESS = "success"
    FAILURE = "failure"
    RETRY = "retry"
    REVOKED = "revoked"


class TaskLog(Model):
    """
    Model for storing Celery task execution logs.

    Tracks task execution status, results, errors, timing, and progress information.
    """
    id = fields.IntField(pk=True)
    task_id = fields.CharField(max_length=255, unique=True, index=True)
    task_name = fields.CharField(max_length=255, index=True)
    status = fields.CharEnumField(TaskStatus, default=TaskStatus.PENDING, index=True)
    payload = fields.JSONField(null=True)
    result = fields.JSONField(null=True)
    error_message = fields.TextField(null=True)
    tenant = fields.ForeignKeyField(
        "models.Tenant",
        related_name="task_logs",
        null=True,
        on_delete=fields.SET_NULL,
    )
    created_at = fields.DatetimeField(auto_now_add=True, index=True)
    started_at = fields.DatetimeField(null=True)
    completed_at = fields.DatetimeField(null=True)
    scheduled_at = fields.DatetimeField(null=True)  # For scheduled tasks
    retry_count = fields.IntField(default=0)
    # Progress tracking
    progress_current = fields.IntField(default=0)
    progress_total = fields.IntField(default=0)
    progress_message = fields.CharField(max_length=500, null=True)

    class Meta:
        table = "task_logs"
        ordering = ["-created_at"]

    def __str__(self):
        return f"TaskLog({self.task_id}: {self.task_name} - {self.status})"

    @property
    def duration_seconds(self) -> float | None:
        """Calculate task execution duration in seconds."""
        if self.started_at and self.completed_at:
            return (self.completed_at - self.started_at).total_seconds()
        return None
