# app/features/audit/v1/routes.py
"""
Audit log API endpoints.
"""

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, Query

from app.core.context import get_correlation_id
from app.core.exceptions import ApplicationException
from app.dependencies.auth import get_current_active_user, get_current_tenant
from app.features.audit.model import AuditAction, AuditLog
from app.features.audit.repository import AuditLogRepository
from app.features.tenants.model import Tenant
from app.features.users.model import User
from app.utils.pagination import PageParams
from app.utils.response import create_success_response, create_paginated_response

router = APIRouter()


@router.get("/", summary="List audit logs")
async def list_audit_logs(
    params: PageParams = Depends(),
    user_email: Optional[str] = Query(None, description="Filter by user email"),
    action: Optional[AuditAction] = Query(None, description="Filter by action"),
    resource_type: Optional[str] = Query(None, description="Filter by resource type"),
    resource_id: Optional[str] = Query(None, description="Filter by resource ID"),
    ip_address: Optional[str] = Query(None, description="Filter by IP address"),
    start_date: Optional[datetime] = Query(None, description="Filter from date"),
    end_date: Optional[datetime] = Query(None, description="Filter to date"),
    tenant: Tenant = Depends(get_current_tenant),
    current_user: User = Depends(get_current_active_user),
):
    """
    List audit logs with pagination and filtering.

    Requires admin role for full access. Regular users can only see their own logs.
    """
    # Non-admins can only see their own logs
    if not current_user.is_admin:
        user_email = current_user.email

    query = AuditLogRepository.list_logs(
        tenant=tenant,
        user_email=user_email,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        ip_address=ip_address,
        start_date=start_date,
        end_date=end_date,
    )

    total = await query.count()
    logs = await query.offset(params.offset).limit(params.limit).all()

    items = [
        {
            "id": log.id,
            "action": log.action.value,
            "resource_type": log.resource_type,
            "resource_id": log.resource_id,
            "user_email": log.user_email,
            "description": log.description,
            "ip_address": log.ip_address,
            "created_at": log.created_at.isoformat(),
        }
        for log in logs
    ]

    return create_paginated_response(
        items=items,
        total=total,
        page=params.page,
        page_size=params.limit,
        request_id=get_correlation_id(),
    )


@router.get("/stats", summary="Get audit statistics")
async def get_audit_stats(
    days: int = Query(7, ge=1, le=90, description="Number of days to analyze"),
    tenant: Tenant = Depends(get_current_tenant),
    current_user: User = Depends(get_current_active_user),
):
    """Get audit log statistics for the tenant."""
    if not current_user.is_admin:
        raise ApplicationException(
            status_code=403,
            detail="Admin access required",
        )

    stats = await AuditLogRepository.get_stats(tenant, days)

    return create_success_response(
        stats,
        request_id=get_correlation_id(),
    )


@router.get("/my-activity", summary="Get current user's activity")
async def get_my_activity(
    days: int = Query(30, ge=1, le=90, description="Number of days"),
    current_user: User = Depends(get_current_active_user),
):
    """Get the current user's recent activity."""
    logs = await AuditLogRepository.get_user_activity(
        user_email=current_user.email,
        days=days,
    )

    items = [
        {
            "id": log.id,
            "action": log.action.value,
            "resource_type": log.resource_type,
            "resource_id": log.resource_id,
            "description": log.description,
            "ip_address": log.ip_address,
            "created_at": log.created_at.isoformat(),
        }
        for log in logs[:100]  # Limit to 100 entries
    ]

    return create_success_response(
        {"logs": items, "total": len(logs)},
        request_id=get_correlation_id(),
    )


@router.get("/resource/{resource_type}/{resource_id}", summary="Get resource history")
async def get_resource_history(
    resource_type: str,
    resource_id: str,
    tenant: Tenant = Depends(get_current_tenant),
    current_user: User = Depends(get_current_active_user),
):
    """Get audit history for a specific resource."""
    logs = await AuditLogRepository.get_resource_history(
        resource_type=resource_type,
        resource_id=resource_id,
    )

    # Filter by tenant
    logs = [log for log in logs if log.tenant_id == tenant.id]

    items = [
        {
            "id": log.id,
            "action": log.action.value,
            "user_email": log.user_email,
            "description": log.description,
            "changes": log.changes,
            "created_at": log.created_at.isoformat(),
        }
        for log in logs
    ]

    return create_success_response(
        {"logs": items, "total": len(items)},
        request_id=get_correlation_id(),
    )


@router.get("/failed-logins", summary="Get failed login attempts")
async def get_failed_logins(
    hours: int = Query(24, ge=1, le=168, description="Hours to look back"),
    ip_address: Optional[str] = Query(None, description="Filter by IP"),
    tenant: Tenant = Depends(get_current_tenant),
    current_user: User = Depends(get_current_active_user),
):
    """Get failed login attempts. Admin only."""
    if not current_user.is_admin:
        raise ApplicationException(
            status_code=403,
            detail="Admin access required",
        )

    logs = await AuditLogRepository.get_failed_logins(
        ip_address=ip_address,
        hours=hours,
    )

    items = [
        {
            "id": log.id,
            "user_email": log.user_email,
            "ip_address": log.ip_address,
            "user_agent": log.user_agent,
            "created_at": log.created_at.isoformat(),
        }
        for log in logs
    ]

    return create_success_response(
        {"logs": items, "total": len(items)},
        request_id=get_correlation_id(),
    )


@router.get("/{log_id}", summary="Get audit log details")
async def get_audit_log(
    log_id: int,
    tenant: Tenant = Depends(get_current_tenant),
    current_user: User = Depends(get_current_active_user),
):
    """Get detailed audit log entry."""
    log = await AuditLogRepository.get_by_id(log_id)

    if not log:
        raise ApplicationException(
            status_code=404,
            detail=f"Audit log {log_id} not found",
        )

    # Check access
    if log.tenant_id != tenant.id:
        raise ApplicationException(
            status_code=404,
            detail=f"Audit log {log_id} not found",
        )

    # Non-admins can only see their own logs
    if not current_user.is_admin and log.user_email != current_user.email:
        raise ApplicationException(
            status_code=403,
            detail="Access denied",
        )

    return create_success_response(
        {
            "id": log.id,
            "action": log.action.value,
            "resource_type": log.resource_type,
            "resource_id": log.resource_id,
            "user_email": log.user_email,
            "description": log.description,
            "request_method": log.request_method,
            "request_path": log.request_path,
            "request_body": log.request_body,
            "response_status": log.response_status,
            "changes": log.changes,
            "ip_address": log.ip_address,
            "user_agent": log.user_agent,
            "correlation_id": log.correlation_id,
            "metadata": log.metadata,
            "created_at": log.created_at.isoformat(),
        },
        request_id=get_correlation_id(),
    )
