# app/features/ip_filter/v1/routes.py
"""
IP filtering API endpoints.
"""

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from app.core.context import get_correlation_id
from app.core.exceptions import ApplicationException
from app.dependencies.auth import get_current_active_user, get_current_tenant
from app.features.ip_filter.model import IPRuleType
from app.features.ip_filter.service import IPFilterService
from app.features.tenants.model import Tenant
from app.features.users.model import User
from app.utils.response import create_success_response

router = APIRouter()


class CreateIPRuleRequest(BaseModel):
    """Request to create an IP rule."""
    rule_type: IPRuleType
    ip_address: str = Field(..., description="IP address or network address")
    cidr: Optional[int] = Field(None, ge=0, le=128, description="CIDR prefix length")
    description: Optional[str] = Field(None, max_length=255)
    expires_at: Optional[datetime] = None
    is_global: bool = Field(False, description="Whether this is a global rule (admin only)")


class CheckIPRequest(BaseModel):
    """Request to check an IP."""
    ip_address: str


@router.get("", summary="List IP rules")
async def list_rules(
    rule_type: Optional[IPRuleType] = None,
    include_expired: bool = False,
    current_user: User = Depends(get_current_active_user),
    tenant: Tenant = Depends(get_current_tenant),
):
    """
    List IP rules for the current tenant.

    Admin users can see global rules as well.
    """
    rules = await IPFilterService.list_rules(
        tenant_id=tenant.id,
        rule_type=rule_type,
        include_expired=include_expired,
    )

    return create_success_response(
        {"rules": rules, "total": len(rules)},
        request_id=get_correlation_id(),
    )


@router.post("", summary="Create IP rule")
async def create_rule(
    payload: CreateIPRuleRequest,
    current_user: User = Depends(get_current_active_user),
    tenant: Tenant = Depends(get_current_tenant),
):
    """
    Create a new IP rule.

    Global rules (is_global=true) require admin access.
    """
    # Only admins can create global rules
    if payload.is_global and not current_user.is_admin:
        raise ApplicationException(status_code=403, detail="Admin access required for global rules")

    tenant_id = None if payload.is_global else tenant.id

    try:
        rule = await IPFilterService.add_rule(
            rule_type=payload.rule_type,
            ip_address=payload.ip_address,
            cidr=payload.cidr,
            tenant_id=tenant_id,
            description=payload.description,
            created_by_id=current_user.id,
            expires_at=payload.expires_at,
        )
    except ValueError as e:
        raise ApplicationException(status_code=400, detail=str(e))

    return create_success_response(
        {
            "id": rule.id,
            "rule_type": rule.rule_type.value,
            "ip_address": rule.ip_address,
            "cidr": rule.cidr,
            "cidr_notation": rule.cidr_notation,
            "description": rule.description,
        },
        request_id=get_correlation_id(),
    )


@router.delete("/{rule_id}", summary="Delete IP rule")
async def delete_rule(
    rule_id: int,
    current_user: User = Depends(get_current_active_user),
    tenant: Tenant = Depends(get_current_tenant),
):
    """
    Delete an IP rule.

    Users can only delete rules for their tenant.
    """
    # Admins can delete any rule, others only tenant rules
    tenant_id = None if current_user.is_admin else tenant.id

    success = await IPFilterService.remove_rule(rule_id, tenant_id)

    if not success:
        raise ApplicationException(status_code=404, detail="Rule not found")

    return create_success_response(
        {"message": "Rule deleted"},
        request_id=get_correlation_id(),
    )


@router.post("/check", summary="Check IP against rules")
async def check_ip(
    payload: CheckIPRequest,
    current_user: User = Depends(get_current_active_user),
    tenant: Tenant = Depends(get_current_tenant),
):
    """
    Check if an IP address is allowed.

    Useful for testing rules before applying them.
    """
    is_allowed, reason = await IPFilterService.check_ip(
        payload.ip_address,
        tenant.id,
    )

    return create_success_response(
        {
            "ip_address": payload.ip_address,
            "allowed": is_allowed,
            "reason": reason,
        },
        request_id=get_correlation_id(),
    )


@router.get("/my-ip", summary="Get current client IP")
async def get_my_ip(request: Request):
    """
    Get the IP address of the current request.

    Useful for users to know what IP to add to allowlist.
    """
    # Get client IP
    forwarded_for = request.headers.get("x-forwarded-for")
    if forwarded_for:
        ip = forwarded_for.split(",")[0].strip()
    elif request.headers.get("x-real-ip"):
        ip = request.headers.get("x-real-ip")
    elif request.client:
        ip = request.client.host
    else:
        ip = "unknown"

    return create_success_response(
        {"ip_address": ip},
        request_id=get_correlation_id(),
    )
