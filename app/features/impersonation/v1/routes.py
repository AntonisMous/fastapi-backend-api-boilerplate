# app/features/impersonation/v1/routes.py
"""
User impersonation API endpoints.
"""

from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field

from app.core.context import get_correlation_id
from app.core.exceptions import ApplicationException
from app.dependencies.auth import get_current_active_user
from app.features.impersonation.service import ImpersonationService
from app.features.users.model import User
from app.utils.response import create_success_response

router = APIRouter()


class StartImpersonationRequest(BaseModel):
    """Request to start impersonation."""
    target_user_id: int = Field(..., description="ID of user to impersonate")
    reason: str = Field(..., min_length=10, max_length=500, description="Reason for impersonation (required for audit)")


class EndImpersonationRequest(BaseModel):
    """Request to end impersonation."""
    session_id: str


@router.post("/start", summary="Start impersonation session")
async def start_impersonation(
    payload: StartImpersonationRequest,
    request: Request,
    current_user: User = Depends(get_current_active_user),
):
    """
    Start impersonating another user.

    **Admin access required.**

    Returns tokens that act as the target user. All actions taken
    while impersonating are logged with the admin's identity.

    The response includes both tokens and an `impersonation_indicator`
    that clients should display to remind the admin they're impersonating.
    """
    if not current_user.is_admin:
        raise ApplicationException(status_code=403, detail="Admin access required")

    tokens, session_id = await ImpersonationService.start_impersonation(
        admin_user=current_user,
        target_user_id=payload.target_user_id,
        reason=payload.reason,
        request=request,
    )

    return create_success_response(
        {
            "access_token": tokens.access_token,
            "refresh_token": tokens.refresh_token,
            "token_type": "bearer",
            "session_id": session_id,
            "impersonation_indicator": {
                "active": True,
                "admin_email": current_user.email,
                "target_user_id": payload.target_user_id,
            },
            "warning": "You are now impersonating another user. All actions are logged.",
        },
        request_id=get_correlation_id(),
    )


@router.post("/end", summary="End impersonation session")
async def end_impersonation(
    payload: EndImpersonationRequest,
    current_user: User = Depends(get_current_active_user),
):
    """
    End an active impersonation session.

    After calling this endpoint, the impersonation tokens are invalidated
    and the admin should use their original tokens.
    """
    if not current_user.is_admin:
        raise ApplicationException(status_code=403, detail="Admin access required")

    success = await ImpersonationService.end_impersonation(
        session_id=payload.session_id,
        admin_user_id=current_user.id,
    )

    if not success:
        raise ApplicationException(status_code=404, detail="Active session not found")

    return create_success_response(
        {"message": "Impersonation session ended"},
        request_id=get_correlation_id(),
    )


@router.get("/sessions", summary="List impersonation sessions")
async def list_sessions(
    admin_user_id: Optional[int] = None,
    target_user_id: Optional[int] = None,
    active_only: bool = False,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(get_current_active_user),
):
    """
    List impersonation sessions.

    **Admin access required.**

    Useful for auditing impersonation activity.
    """
    if not current_user.is_admin:
        raise ApplicationException(status_code=403, detail="Admin access required")

    sessions = await ImpersonationService.list_sessions(
        admin_user_id=admin_user_id,
        target_user_id=target_user_id,
        active_only=active_only,
        limit=limit,
        offset=offset,
    )

    return create_success_response(
        {
            "sessions": sessions,
            "limit": limit,
            "offset": offset,
        },
        request_id=get_correlation_id(),
    )


@router.post("/end-all/{user_id}", summary="End all impersonation sessions for a user")
async def end_all_sessions(
    user_id: int,
    current_user: User = Depends(get_current_active_user),
):
    """
    End all active impersonation sessions for a specific user.

    **Admin access required.**

    Useful when a user reports suspicious activity or for security emergencies.
    """
    if not current_user.is_admin:
        raise ApplicationException(status_code=403, detail="Admin access required")

    count = await ImpersonationService.end_all_sessions(user_id)

    return create_success_response(
        {
            "message": f"Ended {count} impersonation session(s)",
            "sessions_ended": count,
        },
        request_id=get_correlation_id(),
    )
