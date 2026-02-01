# app/features/items/v1/routes.py

from fastapi import APIRouter, Depends, status

from app.dependencies.auth import get_current_active_user, get_current_tenant
from app.features.items.schemas import ItemCreate, ItemUpdate
from app.features.items.service import ItemService
from app.features.tenants.model import Tenant
from app.features.users.model import User
from app.utils.pagination import PageParams
from app.utils.response import create_success_response
from app.core.context import get_correlation_id

router = APIRouter()


@router.post("/", summary="Create a new item", status_code=status.HTTP_201_CREATED)
async def create_item(
    payload: ItemCreate,
    tenant: Tenant = Depends(get_current_tenant),
    user: User = Depends(get_current_active_user),
):
    """Create a new item in the current tenant."""
    item = await ItemService.create_item(payload, tenant, user)
    return create_success_response(item, request_id=get_correlation_id())


@router.get("/", summary="List all items")
async def list_items(
    params: PageParams = Depends(),
    tenant: Tenant = Depends(get_current_tenant),
):
    """List all items in the current tenant with pagination."""
    return await ItemService.list_items(tenant, params)


@router.get("/{item_id}", summary="Get an item by ID")
async def get_item(
    item_id: int,
    tenant: Tenant = Depends(get_current_tenant),
):
    """Get an item by its ID."""
    item = await ItemService.get_item(item_id, tenant)
    return create_success_response(item, request_id=get_correlation_id())


@router.put("/{item_id}", summary="Update an item")
async def update_item(
    item_id: int,
    payload: ItemUpdate,
    tenant: Tenant = Depends(get_current_tenant),
):
    """Update an item by its ID."""
    item = await ItemService.update_item(item_id, payload, tenant)
    return create_success_response(item, request_id=get_correlation_id())


@router.delete("/{item_id}", summary="Delete an item", status_code=status.HTTP_204_NO_CONTENT)
async def delete_item(
    item_id: int,
    tenant: Tenant = Depends(get_current_tenant),
):
    """Delete an item by its ID."""
    await ItemService.delete_item(item_id, tenant)
    return None
