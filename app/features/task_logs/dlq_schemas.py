# app/features/task_logs/dlq_schemas.py
"""
Pydantic schemas for Dead Letter Queue API.
"""

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.features.task_logs.dlq_model import DLQStatus


class DLQEntryOut(BaseModel):
    """Schema for DLQ entry output."""
    id: int
    task_id: str
    task_name: str
    original_queue: str
    payload: Optional[Dict[str, Any]] = None
    error_message: Optional[str] = None
    exception_type: Optional[str] = None
    exception_traceback: Optional[str] = None
    retry_count: int
    status: DLQStatus
    tenant_id: Optional[int] = None
    created_at: datetime
    updated_at: datetime
    retried_at: Optional[datetime] = None
    discarded_at: Optional[datetime] = None
    discarded_by: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class DLQEntryBrief(BaseModel):
    """Brief schema for DLQ entry listing."""
    id: int
    task_id: str
    task_name: str
    original_queue: str
    error_message: Optional[str] = None
    status: DLQStatus
    created_at: datetime
    retry_count: int

    model_config = ConfigDict(from_attributes=True)


class DLQStats(BaseModel):
    """Schema for DLQ statistics."""
    total: int
    pending: int
    retried: int
    discarded: int
    pending_by_task: Dict[str, int] = Field(default_factory=dict)


class DLQRetryRequest(BaseModel):
    """Schema for retrying a DLQ entry."""
    priority: str = Field(default="normal", description="Priority for retry (high/normal/low)")
    delay_seconds: Optional[int] = Field(None, description="Delay before retrying in seconds")


class DLQRetryResponse(BaseModel):
    """Schema for DLQ retry response."""
    entry_id: int
    new_task_id: str
    status: str = "retried"
    message: str


class DLQBulkRequest(BaseModel):
    """Schema for bulk DLQ operations."""
    entry_ids: List[int] = Field(..., min_length=1, max_length=100)


class DLQBulkRetryResponse(BaseModel):
    """Schema for bulk retry response."""
    retried: int
    failed: int
    not_found: int
    new_task_ids: List[str] = Field(default_factory=list)


class DLQBulkDiscardResponse(BaseModel):
    """Schema for bulk discard response."""
    discarded: int
    failed: int
    not_found: int


class DLQDiscardResponse(BaseModel):
    """Schema for discard response."""
    entry_id: int
    status: str = "discarded"
    message: str
