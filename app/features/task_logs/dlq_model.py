# app/features/task_logs/dlq_model.py
"""
Dead Letter Queue (DLQ) model for tracking failed tasks.
"""

from enum import Enum

from tortoise import fields
from tortoise.models import Model


class DLQStatus(str, Enum):
    """DLQ entry status."""
    PENDING = "pending"      # Waiting to be processed
    RETRIED = "retried"      # Has been retried
    DISCARDED = "discarded"  # Permanently discarded


class DeadLetterEntry(Model):
    """
    Model for storing Dead Letter Queue entries.

    Tracks tasks that failed after exhausting all retries, allowing
    manual inspection, retry, or permanent removal.
    """
    id = fields.IntField(pk=True)
    task_id = fields.CharField(max_length=255, unique=True, index=True)
    task_name = fields.CharField(max_length=255, index=True)
    original_queue = fields.CharField(max_length=100)
    payload = fields.JSONField(null=True)
    error_message = fields.TextField(null=True)
    exception_type = fields.CharField(max_length=255, null=True)
    exception_traceback = fields.TextField(null=True)
    retry_count = fields.IntField(default=0)
    status = fields.CharEnumField(DLQStatus, default=DLQStatus.PENDING, index=True)
    tenant = fields.ForeignKeyField(
        "models.Tenant",
        related_name="dlq_entries",
        null=True,
        on_delete=fields.SET_NULL,
    )
    created_at = fields.DatetimeField(auto_now_add=True, index=True)
    updated_at = fields.DatetimeField(auto_now=True)
    retried_at = fields.DatetimeField(null=True)
    discarded_at = fields.DatetimeField(null=True)
    discarded_by = fields.CharField(max_length=255, null=True)  # User email who discarded

    class Meta:
        table = "dead_letter_entries"
        ordering = ["-created_at"]

    def __str__(self):
        return f"DLQ({self.task_id}: {self.task_name} - {self.status})"
