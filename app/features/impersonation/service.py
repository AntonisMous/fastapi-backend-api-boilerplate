# app/features/impersonation/service.py
"""
User impersonation service.
"""

import logging
import secrets
from datetime import datetime, timezone
from typing import Optional

from fastapi import HTTPException, Request, status

from app.core.config import get_settings
from app.core.security import create_access_token, create_refresh_token
from app.features.auth.schemas import TokenPair
from app.features.impersonation.model import ImpersonationLog
from app.features.users.model import User

logger = logging.getLogger(__name__)


class ImpersonationService:
    """
    Service for user impersonation.

    Allows admin users to act as another user while maintaining
    full audit trail of all impersonation sessions.
    """

    @staticmethod
    async def start_impersonation(
        admin_user: User,
        target_user_id: int,
        reason: str,
        request: Request,
    ) -> tuple[TokenPair, str]:
        """
        Start an impersonation session.

        Args:
            admin_user: The admin user starting impersonation
            target_user_id: ID of user to impersonate
            reason: Required reason for impersonation
            request: FastAPI request for context

        Returns:
            Tuple of (tokens, session_id)

        Raises:
            HTTPException if not authorized or target not found
        """
        # Check admin permissions
        if not admin_user.is_admin:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Admin access required for impersonation",
            )

        # Can't impersonate yourself
        if admin_user.id == target_user_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot impersonate yourself",
            )

        # Get target user
        target_user = await User.get_or_none(id=target_user_id)
        if not target_user:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Target user not found",
            )

        # Can't impersonate other admins (optional security measure)
        if target_user.is_admin:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cannot impersonate other admin users",
            )

        # Generate session ID
        session_id = secrets.token_urlsafe(32)

        # Get client info
        ip_address = ImpersonationService._get_client_ip(request)
        user_agent = request.headers.get("user-agent", "")[:500]

        # Create audit log
        log = await ImpersonationLog.create(
            admin_user_id=admin_user.id,
            target_user_id=target_user.id,
            session_id=session_id,
            reason=reason,
            ip_address=ip_address,
            user_agent=user_agent,
        )

        # Create tokens with impersonation context
        token_data = {
            "sub": str(target_user.id),
            "impersonator_id": str(admin_user.id),
            "impersonation_session": session_id,
        }

        access_token = create_access_token(token_data)
        refresh_token = create_refresh_token(token_data)

        logger.warning(
            f"Impersonation started: admin {admin_user.id} ({admin_user.email}) "
            f"-> user {target_user.id} ({target_user.email}). "
            f"Reason: {reason}. Session: {session_id[:8]}..."
        )

        return TokenPair(access_token=access_token, refresh_token=refresh_token), session_id

    @staticmethod
    async def end_impersonation(session_id: str, admin_user_id: int) -> bool:
        """
        End an impersonation session.

        Args:
            session_id: The impersonation session ID
            admin_user_id: The admin user's ID

        Returns:
            True if session was ended
        """
        log = await ImpersonationLog.get_or_none(
            session_id=session_id,
            admin_user_id=admin_user_id,
            is_active=True,
        )

        if not log:
            return False

        log.is_active = False
        log.ended_at = datetime.now(timezone.utc)
        await log.save()

        logger.info(
            f"Impersonation ended: session {session_id[:8]}... "
            f"Duration: {log.duration_seconds}s"
        )

        return True

    @staticmethod
    async def get_active_session(session_id: str) -> Optional[ImpersonationLog]:
        """Get an active impersonation session."""
        return await ImpersonationLog.get_or_none(
            session_id=session_id,
            is_active=True,
        )

    @staticmethod
    async def list_sessions(
        admin_user_id: Optional[int] = None,
        target_user_id: Optional[int] = None,
        active_only: bool = False,
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict]:
        """
        List impersonation sessions.

        Args:
            admin_user_id: Filter by admin user
            target_user_id: Filter by target user
            active_only: Only return active sessions
            limit: Max results
            offset: Result offset

        Returns:
            List of session details
        """
        query = ImpersonationLog.all()

        if admin_user_id:
            query = query.filter(admin_user_id=admin_user_id)

        if target_user_id:
            query = query.filter(target_user_id=target_user_id)

        if active_only:
            query = query.filter(is_active=True)

        logs = await query.order_by("-started_at").offset(offset).limit(limit).prefetch_related(
            "admin_user", "target_user"
        )

        return [
            {
                "id": log.id,
                "session_id": log.session_id[:16] + "...",  # Truncate for security
                "admin_user": {
                    "id": log.admin_user.id,
                    "email": log.admin_user.email,
                },
                "target_user": {
                    "id": log.target_user.id,
                    "email": log.target_user.email,
                },
                "reason": log.reason,
                "ip_address": log.ip_address,
                "is_active": log.is_active,
                "started_at": log.started_at.isoformat(),
                "ended_at": log.ended_at.isoformat() if log.ended_at else None,
                "duration_seconds": log.duration_seconds if log.ended_at else None,
            }
            for log in logs
        ]

    @staticmethod
    async def end_all_sessions(target_user_id: int) -> int:
        """
        End all active impersonation sessions for a target user.

        Useful when a user reports suspicious activity.

        Args:
            target_user_id: The user whose sessions to end

        Returns:
            Number of sessions ended
        """
        logs = await ImpersonationLog.filter(
            target_user_id=target_user_id,
            is_active=True,
        ).all()

        count = 0
        for log in logs:
            log.is_active = False
            log.ended_at = datetime.now(timezone.utc)
            await log.save()
            count += 1

        if count > 0:
            logger.warning(
                f"Ended {count} impersonation sessions for user {target_user_id}"
            )

        return count

    @staticmethod
    def _get_client_ip(request: Request) -> str:
        """Extract client IP from request."""
        forwarded_for = request.headers.get("x-forwarded-for")
        if forwarded_for:
            return forwarded_for.split(",")[0].strip()

        real_ip = request.headers.get("x-real-ip")
        if real_ip:
            return real_ip

        if request.client:
            return request.client.host

        return "unknown"

    @staticmethod
    def is_impersonating(token_payload: dict) -> bool:
        """Check if a token represents an impersonation session."""
        return "impersonator_id" in token_payload

    @staticmethod
    def get_impersonation_context(token_payload: dict) -> Optional[dict]:
        """
        Get impersonation context from token.

        Returns:
            Dict with impersonator_id and session_id if impersonating, else None
        """
        if not ImpersonationService.is_impersonating(token_payload):
            return None

        return {
            "impersonator_id": int(token_payload["impersonator_id"]),
            "session_id": token_payload.get("impersonation_session"),
        }
