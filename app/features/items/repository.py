# app/features/items/repository.py

from typing import Optional

from tortoise.queryset import QuerySet

from app.features.items.model import Item
from app.features.tenants.model import Tenant


class ItemRepository:
    @staticmethod
    def list_items(tenant: Tenant) -> QuerySet[Item]:
        """Get all items for a tenant."""
        return Item.filter(tenant_id=tenant.id)

    @staticmethod
    async def get_item_by_id(item_id: int, tenant: Tenant) -> Optional[Item]:
        """Get an item by ID, scoped to tenant."""
        return await Item.get_or_none(id=item_id, tenant_id=tenant.id)

    @staticmethod
    async def create_item(
        tenant: Tenant,
        user_id: int,
        name: str,
        description: Optional[str] = None,
    ) -> Item:
        """Create a new item for a tenant."""
        return await Item.create(
            tenant_id=tenant.id,
            created_by_id=user_id,
            name=name,
            description=description,
        )

    @staticmethod
    async def update_item(item: Item, **fields) -> Item:
        """Update an item with the given fields."""
        for attr, value in fields.items():
            if value is not None:
                setattr(item, attr, value)
        await item.save()
        return item

    @staticmethod
    async def delete_item(item: Item) -> None:
        """Delete an item."""
        await item.delete()
