# app/features/api_keys/v1/routes.py
"""
API Key management endpoints.
"""

from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.core.context import get_correlation_id
from app.core.exceptions import ApplicationException
from app.dependencies.auth import get_current_active_user, get_current_tenant
from app.features.api_keys.model import APIKey, APIKeyScope
from app.features.api_keys.repository import APIKeyRepository
from app.features.tenants.model import Tenant
from app.features.users.model import User
from app.utils.response import create_success_response

router = APIRouter()


class APIKeyCreate(BaseModel):
    """Schema for creating an API key."""
    name: str = Field(..., min_length=1, max_length=100)
    description: Optional[str] = None
    scopes: List[str] = Field(default_factory=lambda: ["read"])
    expires_at: Optional[datetime] = None
    rate_limit_per_minute: Optional[int] = Field(None, ge=1, le=10000)
    rate_limit_per_day: Optional[int] = Field(None, ge=1, le=1000000)


class APIKeyUpdate(BaseModel):
    """Schema for updating an API key."""
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    description: Optional[str] = None
    scopes: Optional[List[str]] = None
    is_active: Optional[bool] = None


@router.post("/", summary="Create API key")
async def create_api_key(
    data: APIKeyCreate,
    tenant: Tenant = Depends(get_current_tenant),
    current_user: User = Depends(get_current_active_user),
):
    """
    Create a new API key.

    The plain text key is only returned once in this response.
    Store it securely as it cannot be retrieved later.
    """
    if not current_user.is_admin:
        raise ApplicationException(
            status_code=403,
            detail="Admin access required to create API keys",
        )

    # Validate scopes
    valid_scopes = []
    for scope in data.scopes:
        try:
            valid_scopes.append(APIKeyScope(scope))
        except ValueError:
            raise ApplicationException(
                status_code=400,
                detail=f"Invalid scope: {scope}. Valid scopes: {[s.value for s in APIKeyScope]}",
            )

    api_key, plain_key = await APIKeyRepository.create(
        name=data.name,
        tenant=tenant,
        created_by=current_user,
        scopes=valid_scopes,
        description=data.description,
        expires_at=data.expires_at,
        rate_limit_per_minute=data.rate_limit_per_minute,
        rate_limit_per_day=data.rate_limit_per_day,
    )

    return create_success_response(
        {
            "id": api_key.id,
            "name": api_key.name,
            "key": plain_key,  # Only returned once!
            "key_prefix": api_key.key_prefix,
            "scopes": api_key.scopes,
            "expires_at": api_key.expires_at.isoformat() if api_key.expires_at else None,
            "created_at": api_key.created_at.isoformat(),
            "message": "Store this key securely. It will not be shown again.",
        },
        request_id=get_correlation_id(),
    )


@router.get("/", summary="List API keys")
async def list_api_keys(
    include_inactive: bool = False,
    tenant: Tenant = Depends(get_current_tenant),
    current_user: User = Depends(get_current_active_user),
):
    """List all API keys for the tenant."""
    if not current_user.is_admin:
        raise ApplicationException(
            status_code=403,
            detail="Admin access required",
        )

    if include_inactive:
        keys = await APIKeyRepository.list_by_tenant(tenant)
    else:
        keys = await APIKeyRepository.list_active_by_tenant(tenant)

    items = [
        {
            "id": key.id,
            "name": key.name,
            "key_prefix": key.key_prefix,
            "description": key.description,
            "scopes": key.scopes,
            "is_active": key.is_active,
            "expires_at": key.expires_at.isoformat() if key.expires_at else None,
            "last_used_at": key.last_used_at.isoformat() if key.last_used_at else None,
            "usage_count": key.usage_count,
            "created_at": key.created_at.isoformat(),
        }
        for key in keys
    ]

    return create_success_response(
        {"keys": items, "total": len(items)},
        request_id=get_correlation_id(),
    )


@router.get("/{key_id}", summary="Get API key details")
async def get_api_key(
    key_id: int,
    tenant: Tenant = Depends(get_current_tenant),
    current_user: User = Depends(get_current_active_user),
):
    """Get details of a specific API key."""
    if not current_user.is_admin:
        raise ApplicationException(
            status_code=403,
            detail="Admin access required",
        )

    api_key = await APIKeyRepository.get_by_id(key_id)

    if not api_key or api_key.tenant_id != tenant.id:
        raise ApplicationException(
            status_code=404,
            detail=f"API key {key_id} not found",
        )

    return create_success_response(
        {
            "id": api_key.id,
            "name": api_key.name,
            "key_prefix": api_key.key_prefix,
            "description": api_key.description,
            "scopes": api_key.scopes,
            "is_active": api_key.is_active,
            "expires_at": api_key.expires_at.isoformat() if api_key.expires_at else None,
            "last_used_at": api_key.last_used_at.isoformat() if api_key.last_used_at else None,
            "last_used_ip": api_key.last_used_ip,
            "usage_count": api_key.usage_count,
            "rate_limit_per_minute": api_key.rate_limit_per_minute,
            "rate_limit_per_day": api_key.rate_limit_per_day,
            "created_at": api_key.created_at.isoformat(),
            "updated_at": api_key.updated_at.isoformat(),
            "metadata": api_key.metadata,
        },
        request_id=get_correlation_id(),
    )


@router.put("/{key_id}", summary="Update API key")
async def update_api_key(
    key_id: int,
    data: APIKeyUpdate,
    tenant: Tenant = Depends(get_current_tenant),
    current_user: User = Depends(get_current_active_user),
):
    """Update an API key's properties."""
    if not current_user.is_admin:
        raise ApplicationException(
            status_code=403,
            detail="Admin access required",
        )

    api_key = await APIKeyRepository.get_by_id(key_id)

    if not api_key or api_key.tenant_id != tenant.id:
        raise ApplicationException(
            status_code=404,
            detail=f"API key {key_id} not found",
        )

    # Update fields
    if data.name is not None:
        api_key.name = data.name
    if data.description is not None:
        api_key.description = data.description
    if data.is_active is not None:
        api_key.is_active = data.is_active
    if data.scopes is not None:
        valid_scopes = []
        for scope in data.scopes:
            try:
                valid_scopes.append(APIKeyScope(scope).value)
            except ValueError:
                raise ApplicationException(
                    status_code=400,
                    detail=f"Invalid scope: {scope}",
                )
        api_key.scopes = valid_scopes

    await api_key.save()

    return create_success_response(
        {
            "id": api_key.id,
            "name": api_key.name,
            "scopes": api_key.scopes,
            "is_active": api_key.is_active,
            "updated_at": api_key.updated_at.isoformat(),
        },
        request_id=get_correlation_id(),
    )


@router.delete("/{key_id}", summary="Delete API key")
async def delete_api_key(
    key_id: int,
    tenant: Tenant = Depends(get_current_tenant),
    current_user: User = Depends(get_current_active_user),
):
    """Permanently delete an API key."""
    if not current_user.is_admin:
        raise ApplicationException(
            status_code=403,
            detail="Admin access required",
        )

    api_key = await APIKeyRepository.get_by_id(key_id)

    if not api_key or api_key.tenant_id != tenant.id:
        raise ApplicationException(
            status_code=404,
            detail=f"API key {key_id} not found",
        )

    await APIKeyRepository.delete(api_key)

    return create_success_response(
        {"message": f"API key {key_id} deleted"},
        request_id=get_correlation_id(),
    )


@router.post("/{key_id}/deactivate", summary="Deactivate API key")
async def deactivate_api_key(
    key_id: int,
    tenant: Tenant = Depends(get_current_tenant),
    current_user: User = Depends(get_current_active_user),
):
    """Deactivate an API key without deleting it."""
    if not current_user.is_admin:
        raise ApplicationException(
            status_code=403,
            detail="Admin access required",
        )

    api_key = await APIKeyRepository.get_by_id(key_id)

    if not api_key or api_key.tenant_id != tenant.id:
        raise ApplicationException(
            status_code=404,
            detail=f"API key {key_id} not found",
        )

    await APIKeyRepository.deactivate(api_key)

    return create_success_response(
        {"message": f"API key {key_id} deactivated"},
        request_id=get_correlation_id(),
    )


@router.get("/scopes/available", summary="List available scopes")
async def list_available_scopes(
    current_user: User = Depends(get_current_active_user),
):
    """List all available API key scopes."""
    return create_success_response(
        {
            "scopes": [
                {"value": s.value, "name": s.name}
                for s in APIKeyScope
            ]
        },
        request_id=get_correlation_id(),
    )
