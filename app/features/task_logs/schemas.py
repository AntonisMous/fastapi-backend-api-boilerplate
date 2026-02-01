# app/features/task_logs/schemas.py

from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.features.task_logs.model import TaskStatus


class TaskLogOut(BaseModel):
    """Schema for task log output."""
    id: int
    task_id: str
    task_name: str
    status: TaskStatus
    payload: Optional[Dict[str, Any]] = None
    result: Optional[Dict[str, Any]] = None
    error_message: Optional[str] = None
    tenant_id: Optional[int] = None
    created_at: datetime
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    scheduled_at: Optional[datetime] = None
    retry_count: int
    duration_seconds: Optional[float] = None
    # Progress tracking
    progress_current: int = 0
    progress_total: int = 0
    progress_message: Optional[str] = None
    progress_percent: Optional[float] = None

    model_config = ConfigDict(from_attributes=True)

    @property
    def computed_progress_percent(self) -> Optional[float]:
        """Calculate progress percentage."""
        if self.progress_total > 0:
            return round((self.progress_current / self.progress_total) * 100, 2)
        return None


class TaskLogFilter(BaseModel):
    """Schema for filtering task logs."""
    status: Optional[TaskStatus] = None
    task_name: Optional[str] = None
    tenant_id: Optional[int] = None
    created_after: Optional[datetime] = None
    created_before: Optional[datetime] = None


class TaskPriority(str, Enum):
    """Task priority levels."""
    HIGH = "high"
    NORMAL = "normal"
    LOW = "low"


class TaskTriggerRequest(BaseModel):
    """Schema for manually triggering a task."""
    tenant_id: Optional[int] = None
    payload: Optional[Dict[str, Any]] = Field(default_factory=dict)
    priority: TaskPriority = Field(default=TaskPriority.NORMAL, description="Task priority")
    eta: Optional[datetime] = Field(None, description="Schedule task for future execution (UTC)")
    countdown: Optional[int] = Field(None, description="Delay task execution by N seconds")


class TaskTriggerResponse(BaseModel):
    """Schema for task trigger response."""
    task_id: str
    task_name: str
    status: str = "queued"


class TaskRevokeResponse(BaseModel):
    """Schema for task revoke response."""
    task_id: str
    status: str = "revoked"
    terminated: bool = False
    message: str


class TaskStats(BaseModel):
    """Schema for task statistics."""
    total_tasks: int
    pending_tasks: int
    started_tasks: int
    success_tasks: int
    failure_tasks: int
    retry_tasks: int
    revoked_tasks: int
    avg_duration_seconds: Optional[float] = None


class TaskStatsByName(BaseModel):
    """Schema for task statistics by task name."""
    task_name: str
    total: int
    success: int
    failure: int
    avg_duration_seconds: Optional[float] = None


class TaskStatsResponse(BaseModel):
    """Schema for complete task statistics response."""
    overall: TaskStats
    by_task_name: List[TaskStatsByName]
