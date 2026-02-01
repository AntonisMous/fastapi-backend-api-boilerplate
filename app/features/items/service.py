# app/features/items/service.py

from app.features.items.repository import ItemRepository
from app.features.items.schemas import ItemCreate, ItemUpdate, ItemOut
from app.features.tenants.model import Tenant
from app.features.users.model import User
from app.utils.pagination import PageParams, paginate
from app.utils.response import create_paginated_response
from app.core.context import get_correlation_id
from app.core.exceptions import ResourceNotFoundException


class ItemService:
    @staticmethod
    async def list_items(tenant: Tenant, params: PageParams):
        """List all items for the tenant with pagination."""
        items_queryset = ItemRepository.list_items(tenant)
        page = await paginate(items_queryset, params, schema_class=ItemOut)
        return create_paginated_response(page, request_id=get_correlation_id())

    @staticmethod
    async def get_item(item_id: int, tenant: Tenant) -> dict:
        """Get an item by ID."""
        item = await ItemRepository.get_item_by_id(item_id, tenant)
        if not item:
            raise ResourceNotFoundException("Item", str(item_id))
        return ItemOut.model_validate(item).model_dump()

    @staticmethod
    async def create_item(item_data: ItemCreate, tenant: Tenant, user: User) -> dict:
        """Create a new item."""
        item = await ItemRepository.create_item(
            tenant=tenant,
            user_id=user.id,
            name=item_data.name,
            description=item_data.description,
        )
        return ItemOut.model_validate(item).model_dump()

    @staticmethod
    async def update_item(item_id: int, item_data: ItemUpdate, tenant: Tenant) -> dict:
        """Update an item."""
        item = await ItemRepository.get_item_by_id(item_id, tenant)
        if not item:
            raise ResourceNotFoundException("Item", str(item_id))

        update_data = item_data.model_dump(exclude_unset=True)
        await ItemRepository.update_item(item, **update_data)
        return ItemOut.model_validate(item).model_dump()

    @staticmethod
    async def delete_item(item_id: int, tenant: Tenant) -> None:
        """Delete an item."""
        item = await ItemRepository.get_item_by_id(item_id, tenant)
        if not item:
            raise ResourceNotFoundException("Item", str(item_id))
        await ItemRepository.delete_item(item)
