# tests/test_task_logs.py
"""
Tests for task logs feature: API endpoints, repository, and service.
"""

import pytest
from datetime import datetime, timedelta
from httpx import AsyncClient

from app.features.task_logs.model import TaskLog, TaskStatus
from app.features.task_logs.repository import TaskLogRepository


class TestTaskLogRepository:
    """Tests for TaskLogRepository."""

    @pytest.mark.asyncio
    async def test_create_task_log(self, init_db):
        """Test creating a task log entry."""
        task_log = await TaskLogRepository.create_task_log(
            task_id="test-task-123",
            task_name="app.tasks.test_task",
            payload={"key": "value"},
            tenant_id=None,
        )

        assert task_log.task_id == "test-task-123"
        assert task_log.task_name == "app.tasks.test_task"
        assert task_log.status == TaskStatus.PENDING
        assert task_log.payload == {"key": "value"}

    @pytest.mark.asyncio
    async def test_update_task_log(self, init_db):
        """Test updating a task log entry."""
        # Create task log
        task_log = await TaskLogRepository.create_task_log(
            task_id="test-task-456",
            task_name="app.tasks.test_task",
        )

        # Update to started
        started_at = datetime.utcnow()
        updated = await TaskLogRepository.update_task_log(
            task_id="test-task-456",
            status=TaskStatus.STARTED,
            started_at=started_at,
        )

        assert updated.status == TaskStatus.STARTED
        assert updated.started_at == started_at

        # Update to success
        completed_at = datetime.utcnow()
        updated = await TaskLogRepository.update_task_log(
            task_id="test-task-456",
            status=TaskStatus.SUCCESS,
            result={"processed": 10},
            completed_at=completed_at,
        )

        assert updated.status == TaskStatus.SUCCESS
        assert updated.result == {"processed": 10}

    @pytest.mark.asyncio
    async def test_update_task_log_not_found(self, init_db):
        """Test updating a non-existent task log returns None."""
        result = await TaskLogRepository.update_task_log(
            task_id="nonexistent-task",
            status=TaskStatus.SUCCESS,
        )
        assert result is None

    @pytest.mark.asyncio
    async def test_get_by_task_id(self, init_db):
        """Test getting a task log by task ID."""
        await TaskLogRepository.create_task_log(
            task_id="find-me-123",
            task_name="app.tasks.findable",
        )

        found = await TaskLogRepository.get_by_task_id("find-me-123")
        assert found is not None
        assert found.task_name == "app.tasks.findable"

        not_found = await TaskLogRepository.get_by_task_id("not-exist")
        assert not_found is None

    @pytest.mark.asyncio
    async def test_list_task_logs_with_filters(self, init_db):
        """Test listing task logs with various filters."""
        # Create multiple task logs
        await TaskLogRepository.create_task_log(
            task_id="task-1",
            task_name="app.tasks.sync",
        )
        log2 = await TaskLogRepository.create_task_log(
            task_id="task-2",
            task_name="app.tasks.cleanup",
        )
        await TaskLogRepository.update_task_log(
            task_id="task-2",
            status=TaskStatus.SUCCESS,
        )

        # Filter by status
        pending_logs = await TaskLogRepository.list_task_logs(
            status=TaskStatus.PENDING
        ).all()
        assert len(pending_logs) == 1
        assert pending_logs[0].task_id == "task-1"

        success_logs = await TaskLogRepository.list_task_logs(
            status=TaskStatus.SUCCESS
        ).all()
        assert len(success_logs) == 1
        assert success_logs[0].task_id == "task-2"

        # Filter by task name
        sync_logs = await TaskLogRepository.list_task_logs(
            task_name="sync"
        ).all()
        assert len(sync_logs) == 1

    @pytest.mark.asyncio
    async def test_get_task_stats(self, init_db):
        """Test getting task statistics."""
        # Create task logs with different statuses
        await TaskLogRepository.create_task_log(task_id="s1", task_name="task")
        await TaskLogRepository.create_task_log(task_id="s2", task_name="task")
        await TaskLogRepository.create_task_log(task_id="s3", task_name="task")

        await TaskLogRepository.update_task_log("s1", status=TaskStatus.SUCCESS)
        await TaskLogRepository.update_task_log("s2", status=TaskStatus.SUCCESS)
        await TaskLogRepository.update_task_log("s3", status=TaskStatus.FAILURE)

        stats = await TaskLogRepository.get_task_stats()

        assert stats["total_tasks"] == 3
        assert stats["success_tasks"] == 2
        assert stats["failure_tasks"] == 1
        assert stats["pending_tasks"] == 0

    @pytest.mark.asyncio
    async def test_delete_old_logs(self, init_db):
        """Test deleting old task logs."""
        # Create a task log
        task_log = await TaskLogRepository.create_task_log(
            task_id="old-task",
            task_name="app.tasks.old",
        )

        # Manually set created_at to 40 days ago
        task_log.created_at = datetime.utcnow() - timedelta(days=40)
        await task_log.save()

        # Create a recent task log
        await TaskLogRepository.create_task_log(
            task_id="new-task",
            task_name="app.tasks.new",
        )

        # Delete logs older than 30 days
        deleted_count = await TaskLogRepository.delete_old_logs(days=30)

        assert deleted_count == 1

        # Verify old log is deleted
        old = await TaskLogRepository.get_by_task_id("old-task")
        assert old is None

        # Verify new log still exists
        new = await TaskLogRepository.get_by_task_id("new-task")
        assert new is not None


class TestTaskLogAPI:
    """Tests for task logs API endpoints."""

    @pytest.mark.asyncio
    async def test_list_task_logs_empty(self, tenant_authenticated_client: tuple[AsyncClient, dict]):
        """Test listing task logs when none exist."""
        client, _ = tenant_authenticated_client

        response = await client.get("/api/v1/tasks/")

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["data"] == []

    @pytest.mark.asyncio
    async def test_list_task_logs_with_data(self, tenant_authenticated_client: tuple[AsyncClient, dict], init_db):
        """Test listing task logs with data."""
        client, _ = tenant_authenticated_client

        # Create some task logs directly
        await TaskLogRepository.create_task_log(
            task_id="api-test-1",
            task_name="app.tasks.test",
        )

        response = await client.get("/api/v1/tasks/")

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True

    @pytest.mark.asyncio
    async def test_get_task_stats(self, tenant_authenticated_client: tuple[AsyncClient, dict]):
        """Test getting task statistics."""
        client, _ = tenant_authenticated_client

        response = await client.get("/api/v1/tasks/stats")

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert "overall" in data["data"]
        assert "by_task_name" in data["data"]

    @pytest.mark.asyncio
    async def test_list_available_tasks(self, tenant_authenticated_client: tuple[AsyncClient, dict]):
        """Test listing available tasks for triggering."""
        client, _ = tenant_authenticated_client

        response = await client.get("/api/v1/tasks/available")

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert "tasks" in data["data"]
        assert "sync_items_to_broker" in data["data"]["tasks"]
        assert "cleanup_old_task_logs" in data["data"]["tasks"]

    @pytest.mark.asyncio
    async def test_get_task_log_not_found(self, tenant_authenticated_client: tuple[AsyncClient, dict]):
        """Test getting a non-existent task log."""
        client, _ = tenant_authenticated_client

        response = await client.get("/api/v1/tasks/nonexistent-task-id")

        assert response.status_code == 404

    @pytest.mark.asyncio
    async def test_trigger_invalid_task(self, tenant_authenticated_client: tuple[AsyncClient, dict]):
        """Test triggering an invalid task name."""
        client, _ = tenant_authenticated_client

        response = await client.post(
            "/api/v1/tasks/trigger/invalid_task_name",
            json={},
        )

        assert response.status_code == 400
        assert "not available" in response.json()["detail"]


class TestTaskLogModel:
    """Tests for TaskLog model."""

    @pytest.mark.asyncio
    async def test_duration_seconds_property(self, init_db):
        """Test the duration_seconds property calculation."""
        task_log = await TaskLog.create(
            task_id="duration-test",
            task_name="app.tasks.test",
            status=TaskStatus.SUCCESS,
            started_at=datetime(2024, 1, 1, 12, 0, 0),
            completed_at=datetime(2024, 1, 1, 12, 0, 30),
        )

        assert task_log.duration_seconds == 30.0

    @pytest.mark.asyncio
    async def test_duration_seconds_none_when_incomplete(self, init_db):
        """Test duration_seconds is None when task not completed."""
        task_log = await TaskLog.create(
            task_id="incomplete-test",
            task_name="app.tasks.test",
            status=TaskStatus.STARTED,
            started_at=datetime.utcnow(),
        )

        assert task_log.duration_seconds is None

    @pytest.mark.asyncio
    async def test_task_status_enum(self, init_db):
        """Test TaskStatus enum values."""
        assert TaskStatus.PENDING.value == "pending"
        assert TaskStatus.STARTED.value == "started"
        assert TaskStatus.SUCCESS.value == "success"
        assert TaskStatus.FAILURE.value == "failure"
        assert TaskStatus.RETRY.value == "retry"
        assert TaskStatus.REVOKED.value == "revoked"


class TestTaskRevoke:
    """Tests for task revoke/cancellation functionality."""

    @pytest.mark.asyncio
    async def test_revoke_nonexistent_task(self, tenant_authenticated_client: tuple[AsyncClient, dict]):
        """Test revoking a task that doesn't exist."""
        client, _ = tenant_authenticated_client

        response = await client.post("/api/v1/tasks/nonexistent-task-id/revoke")

        assert response.status_code == 404
        assert "not found" in response.json()["detail"]

    @pytest.mark.asyncio
    async def test_revoke_already_completed_task(self, tenant_authenticated_client: tuple[AsyncClient, dict], init_db):
        """Test revoking a task that's already completed fails."""
        client, _ = tenant_authenticated_client

        # Create a completed task
        await TaskLogRepository.create_task_log(
            task_id="completed-task",
            task_name="app.tasks.test",
        )
        await TaskLogRepository.update_task_log(
            task_id="completed-task",
            status=TaskStatus.SUCCESS,
        )

        response = await client.post("/api/v1/tasks/completed-task/revoke")

        assert response.status_code == 400
        assert "already" in response.json()["detail"]

    @pytest.mark.asyncio
    async def test_revoke_already_revoked_task(self, tenant_authenticated_client: tuple[AsyncClient, dict], init_db):
        """Test revoking a task that's already revoked fails."""
        client, _ = tenant_authenticated_client

        # Create a revoked task
        await TaskLogRepository.create_task_log(
            task_id="revoked-task",
            task_name="app.tasks.test",
        )
        await TaskLogRepository.update_task_log(
            task_id="revoked-task",
            status=TaskStatus.REVOKED,
        )

        response = await client.post("/api/v1/tasks/revoked-task/revoke")

        assert response.status_code == 400
        assert "already" in response.json()["detail"]
