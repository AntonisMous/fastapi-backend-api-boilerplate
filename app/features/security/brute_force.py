# app/features/security/brute_force.py
"""
Brute force protection for login attempts.

Provides account lockout after failed login attempts with
configurable thresholds, lockout duration, and progressive delays.
"""

import hashlib
import logging
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Optional

import redis.asyncio as redis

from app.core.config import get_settings
from app.features.notifications.service import NotificationService
from app.features.notifications.model import NotificationType, NotificationPriority

logger = logging.getLogger(__name__)


class LockoutReason(str, Enum):
    """Reason for account lockout."""
    TOO_MANY_ATTEMPTS = "too_many_attempts"
    SUSPICIOUS_ACTIVITY = "suspicious_activity"
    ADMIN_ACTION = "admin_action"


@dataclass
class LoginAttempt:
    """Record of a login attempt."""
    email: str
    ip_address: str
    user_agent: str
    timestamp: float
    success: bool
    failure_reason: Optional[str] = None


@dataclass
class LockoutStatus:
    """Current lockout status for an account."""
    is_locked: bool
    reason: Optional[LockoutReason] = None
    attempts: int = 0
    remaining_attempts: int = 0
    lockout_until: Optional[datetime] = None
    delay_seconds: float = 0  # Progressive delay


@dataclass
class BruteForceConfig:
    """Configuration for brute force protection."""
    # Lockout thresholds
    max_attempts: int = 5
    lockout_duration_minutes: int = 30

    # Progressive delay (each failed attempt adds delay)
    enable_progressive_delay: bool = True
    base_delay_seconds: float = 1.0
    max_delay_seconds: float = 30.0
    delay_multiplier: float = 2.0

    # Tracking windows
    attempt_window_minutes: int = 15  # Window for counting attempts
    ip_attempt_limit: int = 20  # Max attempts from single IP

    # Notifications
    notify_on_lockout: bool = True
    notify_on_suspicious: bool = True

    # Redis key prefixes
    key_prefix: str = "bruteforce"


class BruteForceProtection:
    """
    Brute force protection service.

    Features:
    - Account lockout after N failed attempts
    - Progressive delays between attempts
    - IP-based rate limiting
    - Automatic unlock after timeout
    - User notifications on lockout
    """

    def __init__(self, config: Optional[BruteForceConfig] = None):
        self.config = config or BruteForceConfig()
        self._redis: Optional[redis.Redis] = None

    async def _get_redis(self) -> redis.Redis:
        """Get Redis connection."""
        if self._redis is None:
            settings = get_settings()
            self._redis = redis.from_url(
                settings.celery_broker_url,
                encoding="utf-8",
                decode_responses=True,
            )
        return self._redis

    def _get_account_key(self, email: str) -> str:
        """Get Redis key for account attempts."""
        email_hash = hashlib.sha256(email.lower().encode()).hexdigest()[:16]
        return f"{self.config.key_prefix}:account:{email_hash}"

    def _get_ip_key(self, ip_address: str) -> str:
        """Get Redis key for IP attempts."""
        return f"{self.config.key_prefix}:ip:{ip_address}"

    def _get_lockout_key(self, email: str) -> str:
        """Get Redis key for account lockout."""
        email_hash = hashlib.sha256(email.lower().encode()).hexdigest()[:16]
        return f"{self.config.key_prefix}:lockout:{email_hash}"

    async def check_allowed(self, email: str, ip_address: str) -> LockoutStatus:
        """
        Check if a login attempt is allowed.

        Args:
            email: User email
            ip_address: Client IP address

        Returns:
            LockoutStatus indicating if attempt is allowed
        """
        r = await self._get_redis()

        # Check if account is locked
        lockout_key = self._get_lockout_key(email)
        lockout_data = await r.hgetall(lockout_key)

        if lockout_data:
            lockout_until = datetime.fromisoformat(lockout_data["until"])
            if lockout_until > datetime.now(timezone.utc):
                return LockoutStatus(
                    is_locked=True,
                    reason=LockoutReason(lockout_data["reason"]),
                    attempts=int(lockout_data.get("attempts", 0)),
                    remaining_attempts=0,
                    lockout_until=lockout_until,
                )
            else:
                # Lockout expired, remove it
                await r.delete(lockout_key)

        # Get current attempt count
        account_key = self._get_account_key(email)
        attempts = await r.llen(account_key)

        # Calculate remaining attempts
        remaining = max(0, self.config.max_attempts - attempts)

        # Calculate progressive delay
        delay = 0.0
        if self.config.enable_progressive_delay and attempts > 0:
            delay = min(
                self.config.base_delay_seconds * (self.config.delay_multiplier ** (attempts - 1)),
                self.config.max_delay_seconds,
            )

        # Check IP-based limit
        ip_key = self._get_ip_key(ip_address)
        ip_attempts = await r.llen(ip_key)

        if ip_attempts >= self.config.ip_attempt_limit:
            return LockoutStatus(
                is_locked=True,
                reason=LockoutReason.TOO_MANY_ATTEMPTS,
                attempts=ip_attempts,
                remaining_attempts=0,
                delay_seconds=delay,
            )

        return LockoutStatus(
            is_locked=False,
            attempts=attempts,
            remaining_attempts=remaining,
            delay_seconds=delay,
        )

    async def record_attempt(
        self,
        email: str,
        ip_address: str,
        user_agent: str,
        success: bool,
        failure_reason: Optional[str] = None,
        user_id: Optional[int] = None,
    ) -> LockoutStatus:
        """
        Record a login attempt.

        Args:
            email: User email
            ip_address: Client IP address
            user_agent: Client user agent
            success: Whether login succeeded
            failure_reason: Reason for failure (if failed)
            user_id: User ID (if known, for notifications)

        Returns:
            Updated lockout status
        """
        r = await self._get_redis()
        now = time.time()

        attempt = LoginAttempt(
            email=email.lower(),
            ip_address=ip_address,
            user_agent=user_agent,
            timestamp=now,
            success=success,
            failure_reason=failure_reason,
        )

        if success:
            # Clear failed attempts on successful login
            await self._clear_attempts(email, ip_address)
            return LockoutStatus(is_locked=False, attempts=0, remaining_attempts=self.config.max_attempts)

        # Record failed attempt for account
        account_key = self._get_account_key(email)
        await r.lpush(account_key, f"{now}:{ip_address}")
        await r.expire(account_key, self.config.attempt_window_minutes * 60)

        # Record failed attempt for IP
        ip_key = self._get_ip_key(ip_address)
        await r.lpush(ip_key, f"{now}:{email}")
        await r.expire(ip_key, self.config.attempt_window_minutes * 60)

        # Check if should lock account
        attempts = await r.llen(account_key)

        if attempts >= self.config.max_attempts:
            await self._lock_account(email, LockoutReason.TOO_MANY_ATTEMPTS, attempts, user_id)

            lockout_until = datetime.now(timezone.utc) + timedelta(
                minutes=self.config.lockout_duration_minutes
            )

            return LockoutStatus(
                is_locked=True,
                reason=LockoutReason.TOO_MANY_ATTEMPTS,
                attempts=attempts,
                remaining_attempts=0,
                lockout_until=lockout_until,
            )

        remaining = self.config.max_attempts - attempts

        # Calculate delay
        delay = 0.0
        if self.config.enable_progressive_delay:
            delay = min(
                self.config.base_delay_seconds * (self.config.delay_multiplier ** (attempts - 1)),
                self.config.max_delay_seconds,
            )

        return LockoutStatus(
            is_locked=False,
            attempts=attempts,
            remaining_attempts=remaining,
            delay_seconds=delay,
        )

    async def _lock_account(
        self,
        email: str,
        reason: LockoutReason,
        attempts: int,
        user_id: Optional[int] = None,
    ) -> None:
        """Lock an account."""
        r = await self._get_redis()

        lockout_until = datetime.now(timezone.utc) + timedelta(
            minutes=self.config.lockout_duration_minutes
        )

        lockout_key = self._get_lockout_key(email)
        await r.hset(lockout_key, mapping={
            "reason": reason.value,
            "until": lockout_until.isoformat(),
            "attempts": str(attempts),
            "locked_at": datetime.now(timezone.utc).isoformat(),
        })
        await r.expire(lockout_key, self.config.lockout_duration_minutes * 60 + 60)

        logger.warning(f"Account locked: {email} - {reason.value} ({attempts} attempts)")

        # Send notification
        if self.config.notify_on_lockout and user_id:
            try:
                await NotificationService.create(
                    user_id=user_id,
                    title="Account Temporarily Locked",
                    message=f"Your account has been temporarily locked due to {attempts} failed login attempts. "
                            f"It will be unlocked in {self.config.lockout_duration_minutes} minutes.",
                    notification_type=NotificationType.WARNING,
                    priority=NotificationPriority.HIGH,
                    category="security",
                )
            except Exception as e:
                logger.warning(f"Failed to send lockout notification: {e}")

    async def _clear_attempts(self, email: str, ip_address: str) -> None:
        """Clear failed attempts after successful login."""
        r = await self._get_redis()

        account_key = self._get_account_key(email)
        lockout_key = self._get_lockout_key(email)

        await r.delete(account_key, lockout_key)

    async def unlock_account(self, email: str) -> bool:
        """
        Manually unlock an account (admin action).

        Args:
            email: User email to unlock

        Returns:
            True if account was unlocked
        """
        r = await self._get_redis()

        account_key = self._get_account_key(email)
        lockout_key = self._get_lockout_key(email)

        deleted = await r.delete(account_key, lockout_key)

        if deleted:
            logger.info(f"Account manually unlocked: {email}")

        return deleted > 0

    async def get_attempt_history(
        self,
        email: str,
        limit: int = 10,
    ) -> list[dict]:
        """
        Get recent login attempt history for an account.

        Args:
            email: User email
            limit: Max number of attempts to return

        Returns:
            List of attempt details
        """
        r = await self._get_redis()

        account_key = self._get_account_key(email)
        attempts = await r.lrange(account_key, 0, limit - 1)

        result = []
        for attempt in attempts:
            parts = attempt.split(":", 1)
            if len(parts) == 2:
                timestamp, ip = parts
                result.append({
                    "timestamp": datetime.fromtimestamp(float(timestamp), tz=timezone.utc).isoformat(),
                    "ip_address": ip,
                })

        return result

    async def get_locked_accounts(self) -> list[dict]:
        """Get list of currently locked accounts."""
        r = await self._get_redis()

        pattern = f"{self.config.key_prefix}:lockout:*"
        locked = []

        async for key in r.scan_iter(match=pattern):
            data = await r.hgetall(key)
            if data:
                locked.append({
                    "key": key,
                    "reason": data.get("reason"),
                    "until": data.get("until"),
                    "attempts": int(data.get("attempts", 0)),
                    "locked_at": data.get("locked_at"),
                })

        return locked


# Global instance
brute_force_protection = BruteForceProtection()
