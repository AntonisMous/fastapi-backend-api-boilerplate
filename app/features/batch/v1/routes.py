# app/features/batch/v1/routes.py
"""
Batch operations API endpoints.
"""

from typing import Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.core.context import get_correlation_id
from app.dependencies.auth import get_current_active_user, get_current_tenant
from app.features.batch.service import BatchService
from app.features.items.model import Item
from app.features.tenants.model import Tenant
from app.features.users.model import User
from app.utils.response import create_success_response

router = APIRouter()


class BatchCreateItem(BaseModel):
    """Item data for batch create."""
    name: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = None
    status: str = Field(default="draft")


class BatchUpdateItem(BaseModel):
    """Item data for batch update."""
    id: int
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    description: Optional[str] = None
    status: Optional[str] = None


class BulkCreateRequest(BaseModel):
    """Request for bulk create."""
    items: list[BatchCreateItem] = Field(..., min_length=1, max_length=100)
    use_transaction: bool = Field(True, description="Rollback all on any failure")


class BulkUpdateRequest(BaseModel):
    """Request for bulk update."""
    items: list[BatchUpdateItem] = Field(..., min_length=1, max_length=100)
    use_transaction: bool = Field(True, description="Rollback all on any failure")


class BulkDeleteRequest(BaseModel):
    """Request for bulk delete."""
    ids: list[int] = Field(..., min_length=1, max_length=100)
    soft_delete: bool = Field(False, description="Use soft delete if supported")
    use_transaction: bool = Field(True, description="Rollback all on any failure")


class BulkUpsertRequest(BaseModel):
    """Request for bulk upsert."""
    items: list[BatchCreateItem] = Field(..., min_length=1, max_length=100)
    unique_fields: list[str] = Field(default=["name"], description="Fields to match for update")
    use_transaction: bool = Field(True, description="Rollback all on any failure")


@router.post("/items/create", summary="Bulk create items")
async def bulk_create_items(
    payload: BulkCreateRequest,
    current_user: User = Depends(get_current_active_user),
    tenant: Tenant = Depends(get_current_tenant),
):
    """
    Create multiple items in a single operation.

    If use_transaction is true (default), all items are created in a single
    transaction. If any item fails, all changes are rolled back.
    """
    service = BatchService(Item)

    result = await service.bulk_create(
        items=[item.model_dump() for item in payload.items],
        tenant_id=tenant.id,
        use_transaction=payload.use_transaction,
    )

    return create_success_response(
        {
            "total": result.total,
            "successful": result.successful,
            "failed": result.failed,
            "success_rate": result.success_rate,
            "results": [
                {
                    "index": r.index,
                    "success": r.success,
                    "operation": r.operation,
                    "id": r.id,
                    "error": r.error,
                }
                for r in result.results
            ],
        },
        request_id=get_correlation_id(),
    )


@router.post("/items/update", summary="Bulk update items")
async def bulk_update_items(
    payload: BulkUpdateRequest,
    current_user: User = Depends(get_current_active_user),
    tenant: Tenant = Depends(get_current_tenant),
):
    """
    Update multiple items in a single operation.

    Each item must include its ID. Only provided fields will be updated.
    """
    service = BatchService(Item)

    result = await service.bulk_update(
        items=[item.model_dump(exclude_none=True) for item in payload.items],
        tenant_id=tenant.id,
        use_transaction=payload.use_transaction,
    )

    return create_success_response(
        {
            "total": result.total,
            "successful": result.successful,
            "failed": result.failed,
            "success_rate": result.success_rate,
            "results": [
                {
                    "index": r.index,
                    "success": r.success,
                    "operation": r.operation,
                    "id": r.id,
                    "error": r.error,
                }
                for r in result.results
            ],
        },
        request_id=get_correlation_id(),
    )


@router.post("/items/delete", summary="Bulk delete items")
async def bulk_delete_items(
    payload: BulkDeleteRequest,
    current_user: User = Depends(get_current_active_user),
    tenant: Tenant = Depends(get_current_tenant),
):
    """
    Delete multiple items in a single operation.

    If soft_delete is true and the model supports it, items will be
    soft-deleted instead of permanently removed.
    """
    service = BatchService(Item)

    result = await service.bulk_delete(
        ids=payload.ids,
        tenant_id=tenant.id,
        soft_delete=payload.soft_delete,
        deleted_by_id=current_user.id,
        use_transaction=payload.use_transaction,
    )

    return create_success_response(
        {
            "total": result.total,
            "successful": result.successful,
            "failed": result.failed,
            "success_rate": result.success_rate,
            "results": [
                {
                    "index": r.index,
                    "success": r.success,
                    "operation": r.operation,
                    "id": r.id,
                    "error": r.error,
                }
                for r in result.results
            ],
        },
        request_id=get_correlation_id(),
    )


@router.post("/items/upsert", summary="Bulk upsert items")
async def bulk_upsert_items(
    payload: BulkUpsertRequest,
    current_user: User = Depends(get_current_active_user),
    tenant: Tenant = Depends(get_current_tenant),
):
    """
    Insert or update multiple items based on unique fields.

    Items matching the unique_fields will be updated; others will be created.
    """
    service = BatchService(Item)

    result = await service.bulk_upsert(
        items=[item.model_dump() for item in payload.items],
        unique_fields=payload.unique_fields,
        tenant_id=tenant.id,
        use_transaction=payload.use_transaction,
    )

    return create_success_response(
        {
            "total": result.total,
            "successful": result.successful,
            "failed": result.failed,
            "success_rate": result.success_rate,
            "results": [
                {
                    "index": r.index,
                    "success": r.success,
                    "operation": r.operation,
                    "id": r.id,
                    "error": r.error,
                }
                for r in result.results
            ],
        },
        request_id=get_correlation_id(),
    )
