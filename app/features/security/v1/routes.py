# app/features/security/v1/routes.py
"""
Security API endpoints.
"""

from typing import Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from app.core.context import get_correlation_id
from app.core.exceptions import ApplicationException
from app.dependencies.auth import get_current_active_user
from app.features.security.activity_detection import (
    LoginActivity,
    SecurityAlert,
    activity_detector,
)
from app.features.security.brute_force import brute_force_protection
from app.features.users.model import User
from app.utils.response import create_success_response

router = APIRouter()


class ResolveAlertRequest(BaseModel):
    """Request to resolve a security alert."""
    notes: Optional[str] = Field(None, max_length=500)


@router.get("/login-history", summary="Get login history")
async def get_login_history(
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(get_current_active_user),
):
    """
    Get recent login history for the current user.

    Shows IP addresses, locations, devices, and risk assessments.
    """
    activities = await LoginActivity.filter(
        user_id=current_user.id,
    ).order_by("-created_at").offset(offset).limit(limit)

    return create_success_response(
        {
            "activities": [
                {
                    "id": a.id,
                    "ip_address": a.ip_address,
                    "browser": a.browser,
                    "os": a.os,
                    "device_type": a.device_type,
                    "country": a.country,
                    "city": a.city,
                    "success": a.success,
                    "risk_level": a.risk_level.value,
                    "risk_factors": a.risk_factors,
                    "suspicious": a.suspicious,
                    "created_at": a.created_at.isoformat(),
                }
                for a in activities
            ],
            "limit": limit,
            "offset": offset,
        },
        request_id=get_correlation_id(),
    )


@router.get("/alerts", summary="Get security alerts")
async def get_security_alerts(
    unresolved_only: bool = Query(False),
    limit: int = Query(20, ge=1, le=100),
    current_user: User = Depends(get_current_active_user),
):
    """
    Get security alerts for the current user.

    Alerts are created when suspicious activity is detected.
    """
    alerts = await activity_detector.get_user_alerts(
        user_id=current_user.id,
        unresolved_only=unresolved_only,
        limit=limit,
    )

    return create_success_response(
        {
            "alerts": [
                {
                    "id": a.id,
                    "alert_type": a.alert_type,
                    "title": a.title,
                    "description": a.description,
                    "risk_level": a.risk_level.value,
                    "ip_address": a.ip_address,
                    "location": a.location,
                    "device_info": a.device_info,
                    "is_resolved": a.is_resolved,
                    "resolved_at": a.resolved_at.isoformat() if a.resolved_at else None,
                    "created_at": a.created_at.isoformat(),
                }
                for a in alerts
            ],
        },
        request_id=get_correlation_id(),
    )


@router.post("/alerts/{alert_id}/resolve", summary="Resolve security alert")
async def resolve_alert(
    alert_id: int,
    payload: ResolveAlertRequest,
    current_user: User = Depends(get_current_active_user),
):
    """
    Mark a security alert as resolved.

    Use this to acknowledge an alert that you've reviewed.
    """
    success = await activity_detector.resolve_alert(
        alert_id=alert_id,
        user_id=current_user.id,
        resolved_by_id=current_user.id,
        notes=payload.notes,
    )

    if not success:
        raise ApplicationException(status_code=404, detail="Alert not found")

    return create_success_response(
        {"message": "Alert resolved"},
        request_id=get_correlation_id(),
    )


@router.get("/lockout-status", summary="Get account lockout status")
async def get_lockout_status(
    current_user: User = Depends(get_current_active_user),
):
    """
    Get current account lockout status.

    Shows if account is locked and when it will be unlocked.
    """
    status = await brute_force_protection.check_allowed(
        email=current_user.email,
        ip_address="check",  # Placeholder, just checking account status
    )

    return create_success_response(
        {
            "is_locked": status.is_locked,
            "reason": status.reason.value if status.reason else None,
            "lockout_until": status.lockout_until.isoformat() if status.lockout_until else None,
            "attempts": status.attempts,
            "remaining_attempts": status.remaining_attempts,
        },
        request_id=get_correlation_id(),
    )


@router.get("/trusted-devices", summary="Get trusted devices")
async def get_trusted_devices(
    current_user: User = Depends(get_current_active_user),
):
    """
    Get list of devices that have successfully logged in.

    Based on login history with successful authentications.
    """
    activities = await LoginActivity.filter(
        user_id=current_user.id,
        success=True,
    ).order_by("-created_at").limit(50)

    # Group by device fingerprint
    devices = {}
    for a in activities:
        key = a.device_fingerprint or f"{a.browser}:{a.os}"
        if key not in devices:
            devices[key] = {
                "device_fingerprint": a.device_fingerprint,
                "browser": a.browser,
                "os": a.os,
                "device_type": a.device_type,
                "last_location": f"{a.city}, {a.country}" if a.city else a.country,
                "last_ip": a.ip_address,
                "last_used": a.created_at.isoformat(),
                "login_count": 1,
            }
        else:
            devices[key]["login_count"] += 1

    return create_success_response(
        {"devices": list(devices.values())},
        request_id=get_correlation_id(),
    )


# Admin endpoints

@router.get("/admin/locked-accounts", summary="Get locked accounts (Admin)")
async def get_locked_accounts(
    current_user: User = Depends(get_current_active_user),
):
    """
    Get list of currently locked accounts.

    **Admin access required.**
    """
    if not current_user.is_admin:
        raise ApplicationException(status_code=403, detail="Admin access required")

    locked = await brute_force_protection.get_locked_accounts()

    return create_success_response(
        {"locked_accounts": locked},
        request_id=get_correlation_id(),
    )


@router.post("/admin/unlock/{email}", summary="Unlock account (Admin)")
async def unlock_account(
    email: str,
    current_user: User = Depends(get_current_active_user),
):
    """
    Manually unlock a locked account.

    **Admin access required.**
    """
    if not current_user.is_admin:
        raise ApplicationException(status_code=403, detail="Admin access required")

    success = await brute_force_protection.unlock_account(email)

    return create_success_response(
        {
            "message": "Account unlocked" if success else "Account was not locked",
            "success": success,
        },
        request_id=get_correlation_id(),
    )
