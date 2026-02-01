# app/features/sessions/v1/routes.py
"""
Session management API endpoints.
"""

from typing import Optional

from fastapi import APIRouter, Depends, Request

from app.core.context import get_correlation_id
from app.dependencies.auth import get_current_active_user
from app.features.sessions.service import SessionService
from app.features.users.model import User
from app.utils.response import create_success_response

router = APIRouter()


def get_current_session_id(request: Request) -> Optional[str]:
    """Extract session ID from the current request's JWT."""
    # This would be set by the auth middleware after decoding the JWT
    return getattr(request.state, "session_id", None)


@router.get("", summary="List active sessions")
async def list_sessions(
    request: Request,
    current_user: User = Depends(get_current_active_user),
):
    """
    List all active sessions for the current user.

    Sessions include device info, location, and last activity time.
    The current session is marked with `is_current: true`.
    """
    current_session_id = get_current_session_id(request)

    sessions = await SessionService.list_user_sessions(
        user_id=current_user.id,
        current_session_id=current_session_id,
    )

    return create_success_response(
        {
            "sessions": sessions,
            "total": len(sessions),
        },
        request_id=get_correlation_id(),
    )


@router.delete("/{session_id}", summary="Revoke a session")
async def revoke_session(
    session_id: str,
    request: Request,
    current_user: User = Depends(get_current_active_user),
):
    """
    Revoke a specific session (remote logout).

    Cannot revoke your current session - use the logout endpoint instead.
    """
    current_session_id = get_current_session_id(request)

    success = await SessionService.revoke_session(
        user_id=current_user.id,
        session_id=session_id,
        current_session_id=current_session_id,
    )

    return create_success_response(
        {
            "message": "Session revoked" if success else "Session not found",
            "success": success,
        },
        request_id=get_correlation_id(),
    )


@router.delete("", summary="Revoke all other sessions")
async def revoke_all_sessions(
    request: Request,
    current_user: User = Depends(get_current_active_user),
):
    """
    Revoke all sessions except the current one.

    Useful for "logout from all other devices" functionality.
    """
    current_session_id = get_current_session_id(request)

    count = await SessionService.revoke_all_sessions(
        user_id=current_user.id,
        except_session_id=current_session_id,
    )

    return create_success_response(
        {
            "message": f"Revoked {count} sessions",
            "revoked_count": count,
        },
        request_id=get_correlation_id(),
    )


@router.get("/count", summary="Get session count")
async def get_session_count(
    current_user: User = Depends(get_current_active_user),
):
    """Get the number of active sessions for the current user."""
    count = await SessionService.get_session_count(current_user.id)

    return create_success_response(
        {"active_sessions": count},
        request_id=get_correlation_id(),
    )
