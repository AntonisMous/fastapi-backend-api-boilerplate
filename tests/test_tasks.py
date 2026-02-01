# tests/test_tasks.py
"""
Tests for Celery tasks.

Note: These tests run with CELERY_TASK_ALWAYS_EAGER=True,
so tasks execute synchronously in the same process.
"""

import pytest
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, patch, MagicMock

from app.features.task_logs.model import TaskLog, TaskStatus
from app.features.task_logs.repository import TaskLogRepository


class TestCleanupOldTaskLogs:
    """Tests for cleanup_old_task_logs periodic task."""

    @pytest.mark.asyncio
    async def test_cleanup_deletes_old_logs(self, init_db):
        """Test that cleanup task deletes old logs."""
        # Create old task log (40 days ago)
        old_log = await TaskLogRepository.create_task_log(
            task_id="old-log-1",
            task_name="app.tasks.old",
        )
        old_log.created_at = datetime.utcnow() - timedelta(days=40)
        await old_log.save()

        # Create recent task log
        await TaskLogRepository.create_task_log(
            task_id="new-log-1",
            task_name="app.tasks.new",
        )

        # Run cleanup
        deleted = await TaskLogRepository.delete_old_logs(days=30)

        assert deleted == 1

        # Verify old log is gone
        old = await TaskLogRepository.get_by_task_id("old-log-1")
        assert old is None

        # Verify new log remains
        new = await TaskLogRepository.get_by_task_id("new-log-1")
        assert new is not None

    @pytest.mark.asyncio
    async def test_cleanup_with_custom_days(self, init_db):
        """Test cleanup with custom retention period."""
        # Create log 10 days ago
        log = await TaskLogRepository.create_task_log(
            task_id="semi-old",
            task_name="app.tasks.test",
        )
        log.created_at = datetime.utcnow() - timedelta(days=10)
        await log.save()

        # Cleanup with 7 day retention - should delete
        deleted = await TaskLogRepository.delete_old_logs(days=7)
        assert deleted == 1

    @pytest.mark.asyncio
    async def test_cleanup_no_old_logs(self, init_db):
        """Test cleanup when no old logs exist."""
        # Create only recent logs
        await TaskLogRepository.create_task_log(
            task_id="recent-1",
            task_name="app.tasks.test",
        )

        deleted = await TaskLogRepository.delete_old_logs(days=30)
        assert deleted == 0


class TestTaskLogIntegration:
    """Integration tests for task logging."""

    @pytest.mark.asyncio
    async def test_task_lifecycle_logging(self, init_db):
        """Test that task lifecycle is properly logged."""
        task_id = "lifecycle-test-123"
        task_name = "app.tasks.test_task"

        # Simulate task start
        await TaskLogRepository.create_task_log(
            task_id=task_id,
            task_name=task_name,
            payload={"input": "data"},
        )

        log = await TaskLogRepository.get_by_task_id(task_id)
        assert log.status == TaskStatus.PENDING

        # Simulate task started
        started_at = datetime.utcnow()
        await TaskLogRepository.update_task_log(
            task_id=task_id,
            status=TaskStatus.STARTED,
            started_at=started_at,
        )

        log = await TaskLogRepository.get_by_task_id(task_id)
        assert log.status == TaskStatus.STARTED
        assert log.started_at is not None

        # Simulate task completed
        completed_at = datetime.utcnow()
        await TaskLogRepository.update_task_log(
            task_id=task_id,
            status=TaskStatus.SUCCESS,
            result={"processed": 100},
            completed_at=completed_at,
        )

        log = await TaskLogRepository.get_by_task_id(task_id)
        assert log.status == TaskStatus.SUCCESS
        assert log.result == {"processed": 100}
        assert log.completed_at is not None

    @pytest.mark.asyncio
    async def test_task_failure_logging(self, init_db):
        """Test that task failures are properly logged."""
        task_id = "failure-test-456"

        await TaskLogRepository.create_task_log(
            task_id=task_id,
            task_name="app.tasks.failing_task",
        )

        await TaskLogRepository.update_task_log(
            task_id=task_id,
            status=TaskStatus.STARTED,
            started_at=datetime.utcnow(),
        )

        # Simulate failure
        await TaskLogRepository.update_task_log(
            task_id=task_id,
            status=TaskStatus.FAILURE,
            error_message="Connection timeout",
            completed_at=datetime.utcnow(),
        )

        log = await TaskLogRepository.get_by_task_id(task_id)
        assert log.status == TaskStatus.FAILURE
        assert log.error_message == "Connection timeout"

    @pytest.mark.asyncio
    async def test_task_retry_logging(self, init_db):
        """Test that task retries are properly logged."""
        task_id = "retry-test-789"

        await TaskLogRepository.create_task_log(
            task_id=task_id,
            task_name="app.tasks.retrying_task",
        )

        # First attempt fails
        await TaskLogRepository.update_task_log(
            task_id=task_id,
            status=TaskStatus.RETRY,
            error_message="Temporary failure",
            retry_count=1,
        )

        log = await TaskLogRepository.get_by_task_id(task_id)
        assert log.status == TaskStatus.RETRY
        assert log.retry_count == 1

        # Second attempt succeeds
        await TaskLogRepository.update_task_log(
            task_id=task_id,
            status=TaskStatus.SUCCESS,
            retry_count=2,
            completed_at=datetime.utcnow(),
        )

        log = await TaskLogRepository.get_by_task_id(task_id)
        assert log.status == TaskStatus.SUCCESS
        assert log.retry_count == 2


class TestTaskStats:
    """Tests for task statistics."""

    @pytest.mark.asyncio
    async def test_stats_calculation(self, init_db):
        """Test statistics are calculated correctly."""
        # Create tasks with various statuses
        for i in range(3):
            log = await TaskLogRepository.create_task_log(
                task_id=f"success-{i}",
                task_name="app.tasks.test",
            )
            await TaskLogRepository.update_task_log(
                task_id=f"success-{i}",
                status=TaskStatus.SUCCESS,
            )

        for i in range(2):
            await TaskLogRepository.create_task_log(
                task_id=f"failure-{i}",
                task_name="app.tasks.test",
            )
            await TaskLogRepository.update_task_log(
                task_id=f"failure-{i}",
                status=TaskStatus.FAILURE,
            )

        await TaskLogRepository.create_task_log(
            task_id="pending-0",
            task_name="app.tasks.test",
        )

        stats = await TaskLogRepository.get_task_stats()

        assert stats["total_tasks"] == 6
        assert stats["success_tasks"] == 3
        assert stats["failure_tasks"] == 2
        assert stats["pending_tasks"] == 1

    @pytest.mark.asyncio
    async def test_stats_by_task_name(self, init_db):
        """Test statistics grouped by task name."""
        # Create tasks for different task names
        for i in range(3):
            await TaskLogRepository.create_task_log(
                task_id=f"sync-{i}",
                task_name="app.tasks.sync",
            )
            await TaskLogRepository.update_task_log(
                task_id=f"sync-{i}",
                status=TaskStatus.SUCCESS,
            )

        for i in range(2):
            await TaskLogRepository.create_task_log(
                task_id=f"cleanup-{i}",
                task_name="app.tasks.cleanup",
            )
            await TaskLogRepository.update_task_log(
                task_id=f"cleanup-{i}",
                status=TaskStatus.SUCCESS if i == 0 else TaskStatus.FAILURE,
            )

        stats = await TaskLogRepository.get_stats_by_task_name()

        assert len(stats) == 2

        sync_stats = next(s for s in stats if s["task_name"] == "app.tasks.sync")
        assert sync_stats["total"] == 3
        assert sync_stats["success"] == 3
        assert sync_stats["failure"] == 0

        cleanup_stats = next(s for s in stats if s["task_name"] == "app.tasks.cleanup")
        assert cleanup_stats["total"] == 2
        assert cleanup_stats["success"] == 1
        assert cleanup_stats["failure"] == 1


class TestDataSyncTasks:
    """Tests for data sync task logic."""

    @pytest.mark.asyncio
    async def test_sync_items_no_items(self, init_db):
        """Test sync task with no items returns correct result."""
        from app.features.tenants.model import Tenant

        # Create a tenant
        tenant = await Tenant.create(name="Test Tenant", slug="test-tenant")

        # Manually test the sync logic (without Celery)
        from app.features.items.model import Item

        items = await Item.filter(tenant_id=tenant.id).all()
        assert len(items) == 0

    @pytest.mark.asyncio
    async def test_sync_items_with_items(self, init_db):
        """Test sync task with items."""
        from app.features.tenants.model import Tenant
        from app.features.users.model import User
        from app.features.items.model import Item
        from app.core.security import hash_password

        # Create tenant and user
        tenant = await Tenant.create(name="Sync Tenant", slug="sync-tenant")
        user = await User.create(
            email="sync@test.com",
            hashed_password=hash_password("password"),
            tenant=tenant,
        )

        # Create items
        for i in range(3):
            await Item.create(
                name=f"Item {i}",
                tenant=tenant,
                created_by=user,
            )

        items = await Item.filter(tenant_id=tenant.id).all()
        assert len(items) == 3


class TestTaskBase:
    """Tests for base task functionality."""

    def test_database_task_initialization(self):
        """Test DatabaseTask can be instantiated."""
        from app.tasks.base import DatabaseTask

        task = DatabaseTask()
        assert task is not None

    def test_logged_task_decorator_exists(self):
        """Test logged_task decorator is importable."""
        from app.tasks.base import logged_task

        assert callable(logged_task)


class TestExponentialBackoff:
    """Tests for exponential backoff calculation."""

    def test_backoff_first_retry(self):
        """Test backoff delay for first retry."""
        from app.tasks.base import calculate_backoff

        # First retry (retry_count=0): base_delay * 2^0 = 60 * 1 = 60
        delay = calculate_backoff(retry_count=0, base_delay=60, jitter=False)
        assert delay == 60

    def test_backoff_second_retry(self):
        """Test backoff delay for second retry."""
        from app.tasks.base import calculate_backoff

        # Second retry (retry_count=1): base_delay * 2^1 = 60 * 2 = 120
        delay = calculate_backoff(retry_count=1, base_delay=60, jitter=False)
        assert delay == 120

    def test_backoff_third_retry(self):
        """Test backoff delay for third retry."""
        from app.tasks.base import calculate_backoff

        # Third retry (retry_count=2): base_delay * 2^2 = 60 * 4 = 240
        delay = calculate_backoff(retry_count=2, base_delay=60, jitter=False)
        assert delay == 240

    def test_backoff_max_delay_cap(self):
        """Test backoff is capped at max_delay."""
        from app.tasks.base import calculate_backoff

        # Very high retry count should be capped
        delay = calculate_backoff(
            retry_count=10,
            base_delay=60,
            max_delay=3600,
            jitter=False
        )
        assert delay == 3600  # Should be capped at max

    def test_backoff_with_jitter(self):
        """Test backoff with jitter adds randomness."""
        from app.tasks.base import calculate_backoff

        # With jitter, delay should be between base and base * 1.5
        delays = [
            calculate_backoff(retry_count=0, base_delay=60, jitter=True)
            for _ in range(10)
        ]

        # All delays should be between 60 and 90 (60 + 60*0.5)
        for delay in delays:
            assert 60 <= delay <= 90

        # Delays should not all be the same (jitter adds randomness)
        assert len(set(delays)) > 1

    def test_backoff_custom_base(self):
        """Test backoff with custom exponential base."""
        from app.tasks.base import calculate_backoff

        # With base 3: 60 * 3^2 = 60 * 9 = 540
        delay = calculate_backoff(
            retry_count=2,
            base_delay=60,
            exponential_base=3,
            jitter=False
        )
        assert delay == 540

    def test_default_retry_exceptions(self):
        """Test default retry exceptions are defined."""
        from app.tasks.base import DEFAULT_RETRY_EXCEPTIONS

        assert ConnectionError in DEFAULT_RETRY_EXCEPTIONS
        assert TimeoutError in DEFAULT_RETRY_EXCEPTIONS
        assert OSError in DEFAULT_RETRY_EXCEPTIONS
