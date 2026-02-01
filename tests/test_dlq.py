# tests/test_dlq.py
"""
Tests for Dead Letter Queue (DLQ) functionality.
"""

import pytest
from datetime import datetime
from unittest.mock import AsyncMock, patch, MagicMock

from app.features.task_logs.dlq_model import DeadLetterEntry, DLQStatus
from app.features.task_logs.dlq_repository import DLQRepository
from app.features.task_logs.dlq_schemas import (
    DLQEntryOut,
    DLQEntryBrief,
    DLQStats,
    DLQRetryRequest,
    DLQRetryResponse,
    DLQBulkRequest,
)


class TestDLQSchemas:
    """Tests for DLQ Pydantic schemas."""

    def test_dlq_entry_out_schema(self):
        """Test DLQEntryOut schema."""
        data = {
            "id": 1,
            "task_id": "test-task-123",
            "task_name": "app.tasks.test_task",
            "original_queue": "celery",
            "payload": {"key": "value"},
            "error_message": "Connection refused",
            "exception_type": "ConnectionError",
            "exception_traceback": "Traceback...",
            "retry_count": 3,
            "status": DLQStatus.PENDING,
            "tenant_id": 1,
            "created_at": datetime.utcnow(),
            "updated_at": datetime.utcnow(),
        }

        entry = DLQEntryOut(**data)

        assert entry.id == 1
        assert entry.task_id == "test-task-123"
        assert entry.status == DLQStatus.PENDING

    def test_dlq_entry_brief_schema(self):
        """Test DLQEntryBrief schema."""
        data = {
            "id": 1,
            "task_id": "test-task-123",
            "task_name": "app.tasks.test_task",
            "original_queue": "celery",
            "error_message": "Failed",
            "status": DLQStatus.PENDING,
            "created_at": datetime.utcnow(),
            "retry_count": 1,
        }

        entry = DLQEntryBrief(**data)

        assert entry.id == 1
        assert entry.task_name == "app.tasks.test_task"

    def test_dlq_stats_schema(self):
        """Test DLQStats schema."""
        stats = DLQStats(
            total=100,
            pending=50,
            retried=30,
            discarded=20,
            pending_by_task={"task_a": 25, "task_b": 25},
        )

        assert stats.total == 100
        assert stats.pending == 50
        assert stats.pending_by_task["task_a"] == 25

    def test_dlq_retry_request_schema(self):
        """Test DLQRetryRequest schema."""
        request = DLQRetryRequest(
            priority="high",
            delay_seconds=60,
        )

        assert request.priority == "high"
        assert request.delay_seconds == 60

    def test_dlq_retry_request_defaults(self):
        """Test DLQRetryRequest default values."""
        request = DLQRetryRequest()

        assert request.priority == "normal"
        assert request.delay_seconds is None

    def test_dlq_bulk_request_schema(self):
        """Test DLQBulkRequest schema."""
        request = DLQBulkRequest(entry_ids=[1, 2, 3])

        assert len(request.entry_ids) == 3
        assert 2 in request.entry_ids


class TestDLQRepository:
    """Tests for DLQ repository operations."""

    @pytest.mark.asyncio
    async def test_create_entry(self):
        """Test creating a DLQ entry."""
        with patch.object(DeadLetterEntry, 'create', new_callable=AsyncMock) as mock_create:
            mock_entry = MagicMock()
            mock_entry.id = 1
            mock_entry.task_id = "test-123"
            mock_create.return_value = mock_entry

            entry = await DLQRepository.create_entry(
                task_id="test-123",
                task_name="app.tasks.test",
                original_queue="celery",
                payload={"key": "value"},
                error_message="Failed",
                exception_type="ValueError",
                retry_count=3,
                tenant_id=1,
            )

            mock_create.assert_called_once()
            assert entry.task_id == "test-123"

    @pytest.mark.asyncio
    async def test_get_by_id(self):
        """Test getting DLQ entry by ID."""
        with patch.object(DeadLetterEntry, 'get_or_none', new_callable=AsyncMock) as mock_get:
            mock_entry = MagicMock()
            mock_entry.id = 1
            mock_get.return_value = mock_entry

            entry = await DLQRepository.get_by_id(1)

            mock_get.assert_called_once_with(id=1)
            assert entry.id == 1

    @pytest.mark.asyncio
    async def test_get_by_id_not_found(self):
        """Test getting non-existent DLQ entry."""
        with patch.object(DeadLetterEntry, 'get_or_none', new_callable=AsyncMock) as mock_get:
            mock_get.return_value = None

            entry = await DLQRepository.get_by_id(999)

            assert entry is None

    @pytest.mark.asyncio
    async def test_get_by_task_id(self):
        """Test getting DLQ entry by task ID."""
        with patch.object(DeadLetterEntry, 'get_or_none', new_callable=AsyncMock) as mock_get:
            mock_entry = MagicMock()
            mock_entry.task_id = "test-123"
            mock_get.return_value = mock_entry

            entry = await DLQRepository.get_by_task_id("test-123")

            mock_get.assert_called_once_with(task_id="test-123")
            assert entry.task_id == "test-123"

    @pytest.mark.asyncio
    async def test_mark_as_retried(self):
        """Test marking entry as retried."""
        with patch.object(DeadLetterEntry, 'get_or_none', new_callable=AsyncMock) as mock_get:
            mock_entry = MagicMock()
            mock_entry.id = 1
            mock_entry.status = DLQStatus.PENDING
            mock_entry.retry_count = 0
            mock_entry.save = AsyncMock()
            mock_get.return_value = mock_entry

            entry = await DLQRepository.mark_as_retried(1, "new-task-456")

            assert entry.status == DLQStatus.RETRIED
            assert entry.retry_count == 1
            mock_entry.save.assert_called_once()

    @pytest.mark.asyncio
    async def test_mark_as_retried_not_found(self):
        """Test marking non-existent entry as retried."""
        with patch.object(DeadLetterEntry, 'get_or_none', new_callable=AsyncMock) as mock_get:
            mock_get.return_value = None

            entry = await DLQRepository.mark_as_retried(999)

            assert entry is None

    @pytest.mark.asyncio
    async def test_mark_as_discarded(self):
        """Test marking entry as discarded."""
        with patch.object(DeadLetterEntry, 'get_or_none', new_callable=AsyncMock) as mock_get:
            mock_entry = MagicMock()
            mock_entry.id = 1
            mock_entry.status = DLQStatus.PENDING
            mock_entry.save = AsyncMock()
            mock_get.return_value = mock_entry

            entry = await DLQRepository.mark_as_discarded(1, "user@example.com")

            assert entry.status == DLQStatus.DISCARDED
            assert entry.discarded_by == "user@example.com"
            mock_entry.save.assert_called_once()

    @pytest.mark.asyncio
    async def test_delete_entry(self):
        """Test deleting a DLQ entry."""
        with patch.object(DeadLetterEntry, 'filter') as mock_filter:
            mock_qs = MagicMock()
            mock_qs.delete = AsyncMock(return_value=1)
            mock_filter.return_value = mock_qs

            result = await DLQRepository.delete_entry(1)

            assert result is True
            mock_filter.assert_called_once_with(id=1)

    @pytest.mark.asyncio
    async def test_delete_entry_not_found(self):
        """Test deleting non-existent entry."""
        with patch.object(DeadLetterEntry, 'filter') as mock_filter:
            mock_qs = MagicMock()
            mock_qs.delete = AsyncMock(return_value=0)
            mock_filter.return_value = mock_qs

            result = await DLQRepository.delete_entry(999)

            assert result is False


class TestDLQModel:
    """Tests for DLQ model."""

    def test_dlq_status_enum(self):
        """Test DLQStatus enum values."""
        assert DLQStatus.PENDING == "pending"
        assert DLQStatus.RETRIED == "retried"
        assert DLQStatus.DISCARDED == "discarded"

    def test_dead_letter_entry_str(self):
        """Test DeadLetterEntry string representation."""
        entry = DeadLetterEntry(
            task_id="test-123",
            task_name="app.tasks.test",
            status=DLQStatus.PENDING,
        )

        str_repr = str(entry)

        assert "test-123" in str_repr
        assert "app.tasks.test" in str_repr
        assert "pending" in str_repr
