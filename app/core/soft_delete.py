# app/core/soft_delete.py
"""
Soft delete functionality for Tortoise ORM models.

Provides a mixin that adds soft delete capability, allowing records
to be "deleted" by setting a deleted_at timestamp rather than
actually removing them from the database.
"""

import logging
from datetime import datetime, timezone
from typing import Any, Optional, Type, TypeVar

from tortoise import fields, models
from tortoise.queryset import QuerySet

logger = logging.getLogger(__name__)

T = TypeVar("T", bound="SoftDeleteMixin")


class SoftDeleteQuerySet(QuerySet):
    """
    Custom QuerySet that automatically filters out soft-deleted records.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._include_deleted = False

    def include_deleted(self) -> "SoftDeleteQuerySet":
        """Include soft-deleted records in the results."""
        clone = self._clone()
        clone._include_deleted = True
        return clone

    def only_deleted(self) -> "SoftDeleteQuerySet":
        """Only return soft-deleted records."""
        return self.include_deleted().filter(deleted_at__isnull=False)

    def _clone(self) -> "SoftDeleteQuerySet":
        clone = super()._clone()
        clone._include_deleted = self._include_deleted
        return clone

    async def _execute(self):
        # Add deleted_at filter unless explicitly including deleted
        if not self._include_deleted:
            self._q_objects.append(
                models.Q(deleted_at__isnull=True)
            )
        return await super()._execute()


class SoftDeleteManager:
    """
    Manager that returns SoftDeleteQuerySet by default.
    """

    def __init__(self, model_class: Type["SoftDeleteMixin"]):
        self.model_class = model_class

    def get_queryset(self) -> SoftDeleteQuerySet:
        return SoftDeleteQuerySet(self.model_class)

    def all(self) -> SoftDeleteQuerySet:
        return self.get_queryset()

    def filter(self, *args, **kwargs) -> SoftDeleteQuerySet:
        return self.get_queryset().filter(*args, **kwargs)

    def include_deleted(self) -> SoftDeleteQuerySet:
        return self.get_queryset().include_deleted()

    def only_deleted(self) -> SoftDeleteQuerySet:
        return self.get_queryset().only_deleted()


class SoftDeleteMixin:
    """
    Mixin that adds soft delete functionality to a Tortoise model.

    Usage:
        class Item(SoftDeleteMixin, Model):
            name = fields.CharField(max_length=255)

            class Meta:
                table = "items"

        # Soft delete an item
        await item.soft_delete()

        # Restore a deleted item
        await item.restore()

        # Query only non-deleted items (default)
        items = await Item.filter(status="active").all()

        # Query including deleted items
        items = await Item.all_with_deleted().all()

        # Query only deleted items
        deleted = await Item.deleted_only().all()

        # Hard delete (actually remove from database)
        await item.hard_delete()
    """

    # Soft delete timestamp
    deleted_at: Optional[datetime] = fields.DatetimeField(null=True, default=None)

    # Who deleted the record (optional)
    deleted_by_id: Optional[int] = fields.IntField(null=True, default=None)

    @property
    def is_deleted(self) -> bool:
        """Check if the record is soft-deleted."""
        return self.deleted_at is not None

    async def soft_delete(self, deleted_by_id: Optional[int] = None) -> None:
        """
        Soft delete this record.

        Args:
            deleted_by_id: Optional user ID who performed the deletion
        """
        self.deleted_at = datetime.now(timezone.utc)
        if deleted_by_id:
            self.deleted_by_id = deleted_by_id
        await self.save(update_fields=["deleted_at", "deleted_by_id"])
        logger.debug(f"Soft deleted {self.__class__.__name__} id={self.pk}")

    async def restore(self) -> None:
        """Restore a soft-deleted record."""
        if not self.is_deleted:
            return

        self.deleted_at = None
        self.deleted_by_id = None
        await self.save(update_fields=["deleted_at", "deleted_by_id"])
        logger.debug(f"Restored {self.__class__.__name__} id={self.pk}")

    async def hard_delete(self) -> None:
        """
        Permanently delete this record from the database.

        Use with caution - this cannot be undone!
        """
        await self.delete()
        logger.debug(f"Hard deleted {self.__class__.__name__} id={self.pk}")

    @classmethod
    def all_with_deleted(cls: Type[T]) -> QuerySet:
        """Get QuerySet including soft-deleted records."""
        return cls.all()

    @classmethod
    def deleted_only(cls: Type[T]) -> QuerySet:
        """Get QuerySet of only soft-deleted records."""
        return cls.filter(deleted_at__isnull=False)

    @classmethod
    def active_only(cls: Type[T]) -> QuerySet:
        """Get QuerySet of only non-deleted records (explicit)."""
        return cls.filter(deleted_at__isnull=True)


def soft_delete_model(cls):
    """
    Class decorator that applies soft delete functionality to a model.

    This is an alternative to using the mixin.

    Usage:
        @soft_delete_model
        class Item(Model):
            name = fields.CharField(max_length=255)
    """
    # Add soft delete fields
    cls.deleted_at = fields.DatetimeField(null=True, default=None)
    cls.deleted_by_id = fields.IntField(null=True, default=None)

    # Add methods
    cls.is_deleted = property(lambda self: self.deleted_at is not None)
    cls.soft_delete = SoftDeleteMixin.soft_delete
    cls.restore = SoftDeleteMixin.restore
    cls.hard_delete = SoftDeleteMixin.hard_delete
    cls.all_with_deleted = classmethod(lambda cls: cls.all())
    cls.deleted_only = classmethod(lambda cls: cls.filter(deleted_at__isnull=False))
    cls.active_only = classmethod(lambda cls: cls.filter(deleted_at__isnull=True))

    return cls


class SoftDeleteService:
    """
    Service for managing soft-deleted records.
    """

    @staticmethod
    async def bulk_soft_delete(
        model_class: Type[SoftDeleteMixin],
        filter_kwargs: dict,
        deleted_by_id: Optional[int] = None,
    ) -> int:
        """
        Soft delete multiple records matching the filter.

        Args:
            model_class: The model class
            filter_kwargs: Filter parameters
            deleted_by_id: Optional user ID

        Returns:
            Number of records soft-deleted
        """
        records = await model_class.filter(**filter_kwargs).all()
        count = 0

        for record in records:
            await record.soft_delete(deleted_by_id)
            count += 1

        logger.info(f"Bulk soft deleted {count} {model_class.__name__} records")
        return count

    @staticmethod
    async def bulk_restore(
        model_class: Type[SoftDeleteMixin],
        filter_kwargs: dict,
    ) -> int:
        """
        Restore multiple soft-deleted records matching the filter.

        Args:
            model_class: The model class
            filter_kwargs: Filter parameters

        Returns:
            Number of records restored
        """
        # Query deleted records
        records = await model_class.filter(
            deleted_at__isnull=False,
            **filter_kwargs
        ).all()
        count = 0

        for record in records:
            await record.restore()
            count += 1

        logger.info(f"Bulk restored {count} {model_class.__name__} records")
        return count

    @staticmethod
    async def purge_deleted(
        model_class: Type[SoftDeleteMixin],
        older_than_days: int = 30,
    ) -> int:
        """
        Permanently delete records that have been soft-deleted
        for longer than the retention period.

        Args:
            model_class: The model class
            older_than_days: Retention period in days

        Returns:
            Number of records permanently deleted
        """
        from datetime import timedelta

        cutoff = datetime.now(timezone.utc) - timedelta(days=older_than_days)

        deleted = await model_class.filter(
            deleted_at__isnull=False,
            deleted_at__lt=cutoff,
        ).delete()

        logger.info(
            f"Purged {deleted} {model_class.__name__} records "
            f"(deleted more than {older_than_days} days ago)"
        )
        return deleted

    @staticmethod
    async def get_deleted_stats(model_class: Type[SoftDeleteMixin]) -> dict:
        """
        Get statistics about soft-deleted records.

        Returns:
            Dict with deletion statistics
        """
        total = await model_class.all().count()
        active = await model_class.filter(deleted_at__isnull=True).count()
        deleted = await model_class.filter(deleted_at__isnull=False).count()

        return {
            "model": model_class.__name__,
            "total": total,
            "active": active,
            "deleted": deleted,
            "deleted_percentage": round(deleted / total * 100, 2) if total > 0 else 0,
        }
