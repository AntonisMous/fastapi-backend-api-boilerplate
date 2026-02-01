# app/features/feature_flags/v1/routes.py
"""
Feature flags API endpoints.
"""

from typing import List, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.core.context import get_correlation_id
from app.core.exceptions import ApplicationException
from app.dependencies.auth import get_current_active_user, get_current_tenant
from app.features.feature_flags.model import FeatureFlag, FeatureFlagType
from app.features.feature_flags import service as ff_service
from app.features.tenants.model import Tenant
from app.features.users.model import User
from app.utils.response import create_success_response

router = APIRouter()


class FeatureFlagCreate(BaseModel):
    """Schema for creating a feature flag."""
    key: str = Field(..., min_length=1, max_length=100, pattern=r"^[a-z][a-z0-9_]*$")
    name: str = Field(..., min_length=1, max_length=200)
    description: Optional[str] = None
    flag_type: str = Field(default="boolean")
    is_enabled: bool = False
    percentage: int = Field(default=0, ge=0, le=100)
    metadata: Optional[dict] = None


class FeatureFlagUpdate(BaseModel):
    """Schema for updating a feature flag."""
    name: Optional[str] = Field(None, min_length=1, max_length=200)
    description: Optional[str] = None
    is_enabled: Optional[bool] = None
    percentage: Optional[int] = Field(None, ge=0, le=100)
    metadata: Optional[dict] = None


class TenantTargeting(BaseModel):
    """Schema for tenant targeting."""
    tenant_ids: List[int]


class UserTargeting(BaseModel):
    """Schema for user targeting."""
    user_ids: List[int]


@router.get("/", summary="List feature flags")
async def list_feature_flags(
    current_user: User = Depends(get_current_active_user),
):
    """List all feature flags. Admin only."""
    if not current_user.is_admin:
        raise ApplicationException(
            status_code=403,
            detail="Admin access required",
        )

    flags = await ff_service.list_all_flags()

    return create_success_response(
        {
            "flags": [
                {
                    "id": f.id,
                    "key": f.key,
                    "name": f.name,
                    "description": f.description,
                    "flag_type": f.flag_type.value,
                    "is_enabled": f.is_enabled,
                    "percentage": f.percentage,
                    "enabled_tenants_count": len(f.enabled_tenants),
                    "enabled_users_count": len(f.enabled_users),
                    "created_at": f.created_at.isoformat(),
                    "updated_at": f.updated_at.isoformat(),
                }
                for f in flags
            ]
        },
        request_id=get_correlation_id(),
    )


@router.get("/my-flags", summary="Get my feature flags")
async def get_my_flags(
    current_user: User = Depends(get_current_active_user),
    tenant: Tenant = Depends(get_current_tenant),
):
    """Get all feature flag states for the current user."""
    flags = await ff_service.get_flags_for_user(current_user.id, tenant.id)

    return create_success_response(
        {"flags": flags},
        request_id=get_correlation_id(),
    )


@router.get("/check/{key}", summary="Check if flag is enabled")
async def check_flag(
    key: str,
    current_user: User = Depends(get_current_active_user),
    tenant: Tenant = Depends(get_current_tenant),
):
    """Check if a specific feature flag is enabled for the current user."""
    enabled = await ff_service.is_enabled(key, current_user.id, tenant.id)

    return create_success_response(
        {"key": key, "enabled": enabled},
        request_id=get_correlation_id(),
    )


@router.post("/", summary="Create feature flag")
async def create_feature_flag(
    data: FeatureFlagCreate,
    current_user: User = Depends(get_current_active_user),
):
    """Create a new feature flag. Admin only."""
    if not current_user.is_admin:
        raise ApplicationException(
            status_code=403,
            detail="Admin access required",
        )

    # Check if key already exists
    existing = await ff_service.get_flag(data.key)
    if existing:
        raise ApplicationException(
            status_code=400,
            detail=f"Feature flag '{data.key}' already exists",
        )

    # Validate flag type
    try:
        flag_type = FeatureFlagType(data.flag_type)
    except ValueError:
        raise ApplicationException(
            status_code=400,
            detail=f"Invalid flag type: {data.flag_type}. Valid types: {[t.value for t in FeatureFlagType]}",
        )

    flag = await ff_service.create_flag(
        key=data.key,
        name=data.name,
        description=data.description,
        flag_type=flag_type,
        is_enabled=data.is_enabled,
        percentage=data.percentage,
        created_by_email=current_user.email,
        metadata=data.metadata,
    )

    return create_success_response(
        {
            "id": flag.id,
            "key": flag.key,
            "name": flag.name,
            "is_enabled": flag.is_enabled,
            "created_at": flag.created_at.isoformat(),
        },
        request_id=get_correlation_id(),
    )


@router.get("/{key}", summary="Get feature flag details")
async def get_feature_flag(
    key: str,
    current_user: User = Depends(get_current_active_user),
):
    """Get details of a specific feature flag. Admin only."""
    if not current_user.is_admin:
        raise ApplicationException(
            status_code=403,
            detail="Admin access required",
        )

    flag = await ff_service.get_flag(key)

    if not flag:
        raise ApplicationException(
            status_code=404,
            detail=f"Feature flag '{key}' not found",
        )

    return create_success_response(
        {
            "id": flag.id,
            "key": flag.key,
            "name": flag.name,
            "description": flag.description,
            "flag_type": flag.flag_type.value,
            "is_enabled": flag.is_enabled,
            "percentage": flag.percentage,
            "enabled_tenants": flag.enabled_tenants,
            "disabled_tenants": flag.disabled_tenants,
            "enabled_users": flag.enabled_users,
            "disabled_users": flag.disabled_users,
            "created_by_email": flag.created_by_email,
            "metadata": flag.metadata,
            "created_at": flag.created_at.isoformat(),
            "updated_at": flag.updated_at.isoformat(),
        },
        request_id=get_correlation_id(),
    )


@router.put("/{key}", summary="Update feature flag")
async def update_feature_flag(
    key: str,
    data: FeatureFlagUpdate,
    current_user: User = Depends(get_current_active_user),
):
    """Update a feature flag. Admin only."""
    if not current_user.is_admin:
        raise ApplicationException(
            status_code=403,
            detail="Admin access required",
        )

    updates = data.model_dump(exclude_unset=True)
    flag = await ff_service.update_flag(key, **updates)

    if not flag:
        raise ApplicationException(
            status_code=404,
            detail=f"Feature flag '{key}' not found",
        )

    return create_success_response(
        {
            "key": flag.key,
            "is_enabled": flag.is_enabled,
            "updated_at": flag.updated_at.isoformat(),
        },
        request_id=get_correlation_id(),
    )


@router.delete("/{key}", summary="Delete feature flag")
async def delete_feature_flag(
    key: str,
    current_user: User = Depends(get_current_active_user),
):
    """Delete a feature flag. Admin only."""
    if not current_user.is_admin:
        raise ApplicationException(
            status_code=403,
            detail="Admin access required",
        )

    deleted = await ff_service.delete_flag(key)

    if not deleted:
        raise ApplicationException(
            status_code=404,
            detail=f"Feature flag '{key}' not found",
        )

    return create_success_response(
        {"message": f"Feature flag '{key}' deleted"},
        request_id=get_correlation_id(),
    )


@router.post("/{key}/enable", summary="Enable feature flag globally")
async def enable_flag(
    key: str,
    current_user: User = Depends(get_current_active_user),
):
    """Enable a feature flag globally. Admin only."""
    if not current_user.is_admin:
        raise ApplicationException(
            status_code=403,
            detail="Admin access required",
        )

    flag = await ff_service.update_flag(key, is_enabled=True)

    if not flag:
        raise ApplicationException(
            status_code=404,
            detail=f"Feature flag '{key}' not found",
        )

    return create_success_response(
        {"key": key, "is_enabled": True},
        request_id=get_correlation_id(),
    )


@router.post("/{key}/disable", summary="Disable feature flag globally")
async def disable_flag(
    key: str,
    current_user: User = Depends(get_current_active_user),
):
    """Disable a feature flag globally. Admin only."""
    if not current_user.is_admin:
        raise ApplicationException(
            status_code=403,
            detail="Admin access required",
        )

    flag = await ff_service.update_flag(key, is_enabled=False)

    if not flag:
        raise ApplicationException(
            status_code=404,
            detail=f"Feature flag '{key}' not found",
        )

    return create_success_response(
        {"key": key, "is_enabled": False},
        request_id=get_correlation_id(),
    )


@router.post("/{key}/enable-tenant", summary="Enable flag for tenant")
async def enable_for_tenant(
    key: str,
    data: TenantTargeting,
    current_user: User = Depends(get_current_active_user),
):
    """Enable a feature flag for specific tenants. Admin only."""
    if not current_user.is_admin:
        raise ApplicationException(
            status_code=403,
            detail="Admin access required",
        )

    for tenant_id in data.tenant_ids:
        await ff_service.enable_for_tenant(key, tenant_id)

    return create_success_response(
        {"key": key, "enabled_for_tenants": data.tenant_ids},
        request_id=get_correlation_id(),
    )


@router.post("/{key}/disable-tenant", summary="Disable flag for tenant")
async def disable_for_tenant(
    key: str,
    data: TenantTargeting,
    current_user: User = Depends(get_current_active_user),
):
    """Disable a feature flag for specific tenants. Admin only."""
    if not current_user.is_admin:
        raise ApplicationException(
            status_code=403,
            detail="Admin access required",
        )

    for tenant_id in data.tenant_ids:
        await ff_service.disable_for_tenant(key, tenant_id)

    return create_success_response(
        {"key": key, "disabled_for_tenants": data.tenant_ids},
        request_id=get_correlation_id(),
    )
