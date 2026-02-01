# app/features/search/v1/routes.py
"""
Search API endpoints.
"""

from typing import Optional

from fastapi import APIRouter, Depends, Query

from app.core.context import get_correlation_id
from app.core.exceptions import ApplicationException
from app.dependencies.auth import get_current_active_user, get_current_tenant
from app.features.tenants.model import Tenant
from app.features.users.model import User
from app.features.search.service import get_search_service
from app.utils.response import create_success_response

router = APIRouter()


@router.get("/items", summary="Search items")
async def search_items(
    q: str = Query(..., min_length=1, description="Search query"),
    status: Optional[str] = Query(None, description="Filter by status"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    current_user: User = Depends(get_current_active_user),
    tenant: Tenant = Depends(get_current_tenant),
):
    """
    Search items using full-text search.

    Searches across item name, description, and tags.
    Results are filtered by tenant.
    """
    service = get_search_service()

    response = await service.search_items(
        query=q,
        tenant_id=tenant.id,
        status=status,
        page=page,
        page_size=page_size,
    )

    return create_success_response(
        {
            "query": q,
            "total": response.total,
            "page": response.page,
            "page_size": response.page_size,
            "took_ms": response.took_ms,
            "results": [
                {
                    "id": hit.id,
                    "score": hit.score,
                    "name": hit.source.get("name"),
                    "description": hit.source.get("description"),
                    "status": hit.source.get("status"),
                    "highlights": hit.highlights,
                }
                for hit in response.hits
            ],
        },
        request_id=get_correlation_id(),
    )


@router.get("/users", summary="Search users")
async def search_users(
    q: str = Query(..., min_length=1, description="Search query"),
    is_active: Optional[bool] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    current_user: User = Depends(get_current_active_user),
    tenant: Tenant = Depends(get_current_tenant),
):
    """
    Search users using full-text search.

    Searches across user email and name.
    Admin access required.
    """
    if not current_user.is_admin:
        raise ApplicationException(status_code=403, detail="Admin access required")

    service = get_search_service()

    response = await service.search_users(
        query=q,
        tenant_id=tenant.id,
        is_active=is_active,
        page=page,
        page_size=page_size,
    )

    return create_success_response(
        {
            "query": q,
            "total": response.total,
            "page": response.page,
            "page_size": response.page_size,
            "took_ms": response.took_ms,
            "results": [
                {
                    "id": hit.id,
                    "score": hit.score,
                    "email": hit.source.get("email"),
                    "full_name": hit.source.get("full_name"),
                    "is_active": hit.source.get("is_active"),
                    "highlights": hit.highlights,
                }
                for hit in response.hits
            ],
        },
        request_id=get_correlation_id(),
    )


@router.post("/reindex/items", summary="Reindex all items")
async def reindex_items(
    current_user: User = Depends(get_current_active_user),
    tenant: Tenant = Depends(get_current_tenant),
):
    """
    Reindex all items for the tenant.

    Admin access required. This operation may take some time.
    """
    if not current_user.is_admin:
        raise ApplicationException(status_code=403, detail="Admin access required")

    service = get_search_service()
    count = await service.reindex_all_items(tenant_id=tenant.id)

    return create_success_response(
        {
            "message": f"Reindexed {count} items",
            "count": count,
        },
        request_id=get_correlation_id(),
    )


@router.get("/health", summary="Search engine health")
async def search_health(
    current_user: User = Depends(get_current_active_user),
):
    """Check search engine health."""
    service = get_search_service()
    healthy = await service.health_check()

    return create_success_response(
        {
            "status": "healthy" if healthy else "unhealthy",
            "engine": "search",
        },
        request_id=get_correlation_id(),
    )
