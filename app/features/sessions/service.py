# app/features/sessions/service.py
"""
Session management service.
"""

import hashlib
import logging
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import HTTPException, Request, status
from user_agents import parse as parse_user_agent

from app.core.config import get_settings
from app.features.sessions.model import UserSession

logger = logging.getLogger(__name__)


class SessionService:
    """Service for managing user sessions."""

    @staticmethod
    def generate_session_id() -> str:
        """Generate a unique session identifier."""
        return secrets.token_urlsafe(32)

    @staticmethod
    def hash_token(token: str) -> str:
        """Hash a token for secure storage."""
        return hashlib.sha256(token.encode()).hexdigest()

    @staticmethod
    def parse_device_info(request: Request) -> dict:
        """Extract device info from request headers."""
        user_agent_string = request.headers.get("user-agent", "")
        user_agent = parse_user_agent(user_agent_string)

        device_type = "unknown"
        if user_agent.is_mobile:
            device_type = "mobile"
        elif user_agent.is_tablet:
            device_type = "tablet"
        elif user_agent.is_pc:
            device_type = "desktop"
        elif user_agent.is_bot:
            device_type = "bot"

        browser = f"{user_agent.browser.family}"
        if user_agent.browser.version_string:
            browser += f" {user_agent.browser.version_string}"

        os = f"{user_agent.os.family}"
        if user_agent.os.version_string:
            os += f" {user_agent.os.version_string}"

        device_name = f"{browser} on {os}"

        return {
            "device_name": device_name,
            "device_type": device_type,
            "browser": user_agent.browser.family,
            "os": user_agent.os.family,
        }

    @staticmethod
    def get_client_ip(request: Request) -> str:
        """Extract client IP from request, handling proxies."""
        # Check for forwarded headers (reverse proxy)
        forwarded_for = request.headers.get("x-forwarded-for")
        if forwarded_for:
            # Take the first IP (original client)
            return forwarded_for.split(",")[0].strip()

        real_ip = request.headers.get("x-real-ip")
        if real_ip:
            return real_ip

        # Fallback to direct connection
        if request.client:
            return request.client.host

        return "unknown"

    @staticmethod
    async def create_session(
        user_id: int,
        request: Request,
        refresh_token: Optional[str] = None,
    ) -> UserSession:
        """
        Create a new session for a user.

        Args:
            user_id: The user ID
            request: The FastAPI request object
            refresh_token: Optional refresh token to associate

        Returns:
            Created session
        """
        settings = get_settings()

        session_id = SessionService.generate_session_id()
        device_info = SessionService.parse_device_info(request)
        ip_address = SessionService.get_client_ip(request)

        # Calculate expiration (same as refresh token)
        expires_at = datetime.now(timezone.utc) + timedelta(
            minutes=settings.refresh_token_expire_minutes
        )

        session = await UserSession.create(
            user_id=user_id,
            session_id=session_id,
            refresh_token_hash=SessionService.hash_token(refresh_token) if refresh_token else None,
            device_name=device_info["device_name"],
            device_type=device_info["device_type"],
            browser=device_info["browser"],
            os=device_info["os"],
            ip_address=ip_address,
            expires_at=expires_at,
        )

        logger.info(f"Created session {session_id[:8]}... for user {user_id}")
        return session

    @staticmethod
    async def get_session(session_id: str) -> Optional[UserSession]:
        """Get a session by ID."""
        return await UserSession.get_or_none(
            session_id=session_id,
            is_active=True,
        )

    @staticmethod
    async def validate_session(session_id: str) -> bool:
        """
        Validate that a session is active and not expired.

        Returns:
            True if session is valid
        """
        session = await UserSession.get_or_none(session_id=session_id)

        if not session:
            return False

        if not session.is_active:
            return False

        if session.expires_at < datetime.now(timezone.utc):
            # Mark as inactive
            session.is_active = False
            await session.save()
            return False

        # Update last active time
        session.last_active_at = datetime.now(timezone.utc)
        await session.save()

        return True

    @staticmethod
    async def update_activity(session_id: str) -> None:
        """Update the last activity timestamp for a session."""
        session = await UserSession.get_or_none(session_id=session_id)
        if session:
            session.last_active_at = datetime.now(timezone.utc)
            await session.save()

    @staticmethod
    async def list_user_sessions(
        user_id: int,
        current_session_id: Optional[str] = None,
    ) -> list[dict]:
        """
        List all active sessions for a user.

        Args:
            user_id: The user ID
            current_session_id: The requesting session's ID (to mark as current)

        Returns:
            List of session info dicts
        """
        sessions = await UserSession.filter(
            user_id=user_id,
            is_active=True,
        ).order_by("-last_active_at")

        result = []
        for session in sessions:
            # Check if expired
            if session.expires_at < datetime.now(timezone.utc):
                session.is_active = False
                await session.save()
                continue

            result.append({
                "id": session.session_id,
                "device_name": session.device_name,
                "device_type": session.device_type,
                "browser": session.browser,
                "os": session.os,
                "ip_address": session.ip_address,
                "location": session.location,
                "is_current": session.session_id == current_session_id,
                "created_at": session.created_at.isoformat(),
                "last_active_at": session.last_active_at.isoformat(),
            })

        return result

    @staticmethod
    async def revoke_session(
        user_id: int,
        session_id: str,
        current_session_id: Optional[str] = None,
    ) -> bool:
        """
        Revoke a specific session.

        Args:
            user_id: The user ID (for ownership check)
            session_id: The session to revoke
            current_session_id: The requesting session (can't revoke self)

        Returns:
            True if session was revoked
        """
        if session_id == current_session_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot revoke your current session. Use logout instead.",
            )

        session = await UserSession.get_or_none(
            user_id=user_id,
            session_id=session_id,
            is_active=True,
        )

        if not session:
            return False

        session.is_active = False
        session.revoked_at = datetime.now(timezone.utc)
        await session.save()

        logger.info(f"Revoked session {session_id[:8]}... for user {user_id}")
        return True

    @staticmethod
    async def revoke_all_sessions(
        user_id: int,
        except_session_id: Optional[str] = None,
    ) -> int:
        """
        Revoke all sessions for a user.

        Args:
            user_id: The user ID
            except_session_id: Optional session to keep (current session)

        Returns:
            Number of sessions revoked
        """
        query = UserSession.filter(user_id=user_id, is_active=True)

        if except_session_id:
            query = query.exclude(session_id=except_session_id)

        sessions = await query.all()
        count = 0

        for session in sessions:
            session.is_active = False
            session.revoked_at = datetime.now(timezone.utc)
            await session.save()
            count += 1

        logger.info(f"Revoked {count} sessions for user {user_id}")
        return count

    @staticmethod
    async def cleanup_expired_sessions() -> int:
        """
        Clean up expired sessions.

        Should be run periodically via Celery Beat.
        """
        expired = await UserSession.filter(
            is_active=True,
            expires_at__lt=datetime.now(timezone.utc),
        ).all()

        count = 0
        for session in expired:
            session.is_active = False
            await session.save()
            count += 1

        if count > 0:
            logger.info(f"Cleaned up {count} expired sessions")

        return count

    @staticmethod
    async def get_session_count(user_id: int) -> int:
        """Get the number of active sessions for a user."""
        return await UserSession.filter(
            user_id=user_id,
            is_active=True,
            expires_at__gt=datetime.now(timezone.utc),
        ).count()
