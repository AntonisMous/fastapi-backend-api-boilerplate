# app/features/batch/service.py
"""
Batch operations service.
"""

import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Generic, Optional, Type, TypeVar

from pydantic import BaseModel
from tortoise.models import Model
from tortoise.transactions import in_transaction

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=Model)


class BatchOperation(str, Enum):
    """Batch operation types."""
    CREATE = "create"
    UPDATE = "update"
    DELETE = "delete"
    UPSERT = "upsert"


@dataclass
class BatchItemResult:
    """Result for a single item in a batch operation."""
    index: int
    success: bool
    operation: str
    id: Optional[int] = None
    error: Optional[str] = None
    data: Optional[dict] = None


@dataclass
class BatchResult:
    """Result of a batch operation."""
    total: int
    successful: int
    failed: int
    results: list[BatchItemResult] = field(default_factory=list)

    @property
    def success_rate(self) -> float:
        """Calculate success rate percentage."""
        if self.total == 0:
            return 100.0
        return round(self.successful / self.total * 100, 2)


class BatchService(Generic[T]):
    """
    Generic batch operations service.

    Supports bulk create, update, delete, and upsert operations
    with transaction support and detailed result reporting.

    Usage:
        service = BatchService(Item)

        # Bulk create
        result = await service.bulk_create(
            items=[{"name": "Item 1"}, {"name": "Item 2"}],
            tenant_id=1,
        )

        # Bulk update
        result = await service.bulk_update(
            items=[{"id": 1, "name": "Updated"}],
            tenant_id=1,
        )

        # Bulk delete
        result = await service.bulk_delete(
            ids=[1, 2, 3],
            tenant_id=1,
        )
    """

    def __init__(
        self,
        model_class: Type[T],
        id_field: str = "id",
        tenant_field: Optional[str] = "tenant_id",
    ):
        self.model_class = model_class
        self.id_field = id_field
        self.tenant_field = tenant_field

    async def bulk_create(
        self,
        items: list[dict],
        tenant_id: Optional[int] = None,
        validate_fn: Optional[Callable[[dict], dict]] = None,
        use_transaction: bool = True,
    ) -> BatchResult:
        """
        Create multiple records in bulk.

        Args:
            items: List of dictionaries with field values
            tenant_id: Optional tenant ID to add to all items
            validate_fn: Optional validation function for each item
            use_transaction: Whether to use a transaction (rollback on error)

        Returns:
            BatchResult with details of each operation
        """
        results = []
        successful = 0
        failed = 0

        async def do_create():
            nonlocal successful, failed

            for idx, item_data in enumerate(items):
                try:
                    # Validate if function provided
                    if validate_fn:
                        item_data = validate_fn(item_data)

                    # Add tenant ID if applicable
                    if self.tenant_field and tenant_id:
                        item_data[self.tenant_field] = tenant_id

                    # Create the record
                    record = await self.model_class.create(**item_data)

                    results.append(BatchItemResult(
                        index=idx,
                        success=True,
                        operation=BatchOperation.CREATE.value,
                        id=record.pk,
                        data=item_data,
                    ))
                    successful += 1

                except Exception as e:
                    logger.warning(f"Batch create failed for item {idx}: {e}")
                    results.append(BatchItemResult(
                        index=idx,
                        success=False,
                        operation=BatchOperation.CREATE.value,
                        error=str(e),
                        data=item_data,
                    ))
                    failed += 1

                    if use_transaction:
                        raise  # Rollback transaction

        if use_transaction:
            try:
                async with in_transaction():
                    await do_create()
            except Exception:
                # Transaction rolled back, mark all as failed
                pass
        else:
            await do_create()

        return BatchResult(
            total=len(items),
            successful=successful,
            failed=failed,
            results=results,
        )

    async def bulk_update(
        self,
        items: list[dict],
        tenant_id: Optional[int] = None,
        validate_fn: Optional[Callable[[dict], dict]] = None,
        use_transaction: bool = True,
    ) -> BatchResult:
        """
        Update multiple records in bulk.

        Args:
            items: List of dicts with 'id' and fields to update
            tenant_id: Optional tenant ID for ownership validation
            validate_fn: Optional validation function
            use_transaction: Whether to use a transaction

        Returns:
            BatchResult with details
        """
        results = []
        successful = 0
        failed = 0

        async def do_update():
            nonlocal successful, failed

            for idx, item_data in enumerate(items):
                try:
                    item_id = item_data.pop(self.id_field, None)
                    if item_id is None:
                        raise ValueError(f"Missing '{self.id_field}' field")

                    # Validate if function provided
                    if validate_fn:
                        item_data = validate_fn(item_data)

                    # Build query
                    query = {self.id_field: item_id}
                    if self.tenant_field and tenant_id:
                        query[self.tenant_field] = tenant_id

                    # Find and update record
                    record = await self.model_class.get_or_none(**query)
                    if record is None:
                        raise ValueError(f"Record with {self.id_field}={item_id} not found")

                    # Update fields
                    for key, value in item_data.items():
                        setattr(record, key, value)

                    await record.save()

                    results.append(BatchItemResult(
                        index=idx,
                        success=True,
                        operation=BatchOperation.UPDATE.value,
                        id=item_id,
                        data=item_data,
                    ))
                    successful += 1

                except Exception as e:
                    logger.warning(f"Batch update failed for item {idx}: {e}")
                    results.append(BatchItemResult(
                        index=idx,
                        success=False,
                        operation=BatchOperation.UPDATE.value,
                        error=str(e),
                        data=item_data,
                    ))
                    failed += 1

                    if use_transaction:
                        raise

        if use_transaction:
            try:
                async with in_transaction():
                    await do_update()
            except Exception:
                pass
        else:
            await do_update()

        return BatchResult(
            total=len(items),
            successful=successful,
            failed=failed,
            results=results,
        )

    async def bulk_delete(
        self,
        ids: list[int],
        tenant_id: Optional[int] = None,
        soft_delete: bool = False,
        deleted_by_id: Optional[int] = None,
        use_transaction: bool = True,
    ) -> BatchResult:
        """
        Delete multiple records in bulk.

        Args:
            ids: List of record IDs to delete
            tenant_id: Optional tenant ID for ownership validation
            soft_delete: Use soft delete if model supports it
            deleted_by_id: User ID for soft delete audit
            use_transaction: Whether to use a transaction

        Returns:
            BatchResult with details
        """
        results = []
        successful = 0
        failed = 0

        async def do_delete():
            nonlocal successful, failed

            for idx, item_id in enumerate(ids):
                try:
                    # Build query
                    query = {self.id_field: item_id}
                    if self.tenant_field and tenant_id:
                        query[self.tenant_field] = tenant_id

                    record = await self.model_class.get_or_none(**query)
                    if record is None:
                        raise ValueError(f"Record with {self.id_field}={item_id} not found")

                    if soft_delete and hasattr(record, "soft_delete"):
                        await record.soft_delete(deleted_by_id)
                    else:
                        await record.delete()

                    results.append(BatchItemResult(
                        index=idx,
                        success=True,
                        operation=BatchOperation.DELETE.value,
                        id=item_id,
                    ))
                    successful += 1

                except Exception as e:
                    logger.warning(f"Batch delete failed for item {idx}: {e}")
                    results.append(BatchItemResult(
                        index=idx,
                        success=False,
                        operation=BatchOperation.DELETE.value,
                        id=item_id,
                        error=str(e),
                    ))
                    failed += 1

                    if use_transaction:
                        raise

        if use_transaction:
            try:
                async with in_transaction():
                    await do_delete()
            except Exception:
                pass
        else:
            await do_delete()

        return BatchResult(
            total=len(ids),
            successful=successful,
            failed=failed,
            results=results,
        )

    async def bulk_upsert(
        self,
        items: list[dict],
        unique_fields: list[str],
        tenant_id: Optional[int] = None,
        validate_fn: Optional[Callable[[dict], dict]] = None,
        use_transaction: bool = True,
    ) -> BatchResult:
        """
        Upsert (insert or update) multiple records.

        Args:
            items: List of dictionaries with field values
            unique_fields: Fields to match for finding existing records
            tenant_id: Optional tenant ID
            validate_fn: Optional validation function
            use_transaction: Whether to use a transaction

        Returns:
            BatchResult with details
        """
        results = []
        successful = 0
        failed = 0

        async def do_upsert():
            nonlocal successful, failed

            for idx, item_data in enumerate(items):
                try:
                    # Validate if function provided
                    if validate_fn:
                        item_data = validate_fn(item_data)

                    # Build lookup query from unique fields
                    lookup = {field: item_data[field] for field in unique_fields if field in item_data}
                    if self.tenant_field and tenant_id:
                        lookup[self.tenant_field] = tenant_id
                        item_data[self.tenant_field] = tenant_id

                    # Try to find existing record
                    record = await self.model_class.get_or_none(**lookup)

                    if record:
                        # Update existing
                        for key, value in item_data.items():
                            if key not in unique_fields:
                                setattr(record, key, value)
                        await record.save()
                        operation = BatchOperation.UPDATE.value
                    else:
                        # Create new
                        record = await self.model_class.create(**item_data)
                        operation = BatchOperation.CREATE.value

                    results.append(BatchItemResult(
                        index=idx,
                        success=True,
                        operation=operation,
                        id=record.pk,
                        data=item_data,
                    ))
                    successful += 1

                except Exception as e:
                    logger.warning(f"Batch upsert failed for item {idx}: {e}")
                    results.append(BatchItemResult(
                        index=idx,
                        success=False,
                        operation=BatchOperation.UPSERT.value,
                        error=str(e),
                        data=item_data,
                    ))
                    failed += 1

                    if use_transaction:
                        raise

        if use_transaction:
            try:
                async with in_transaction():
                    await do_upsert()
            except Exception:
                pass
        else:
            await do_upsert()

        return BatchResult(
            total=len(items),
            successful=successful,
            failed=failed,
            results=results,
        )
