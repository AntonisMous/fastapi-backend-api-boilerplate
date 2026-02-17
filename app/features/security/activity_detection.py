# app/features/security/activity_detection.py
"""
Suspicious activity detection for login and account security.

Detects anomalies like unusual locations, devices, times, and
alerts users of potentially suspicious activity.
"""

import hashlib
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Optional

from tortoise import fields
from tortoise.models import Model

from app.features.notifications.service import NotificationService
from app.features.notifications.model import NotificationType, NotificationPriority

logger = logging.getLogger(__name__)


class RiskLevel(str, Enum):
    """Risk level for suspicious activity."""
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class ActivityType(str, Enum):
    """Types of activities to monitor."""
    LOGIN = "login"
    PASSWORD_CHANGE = "password_change"
    MFA_DISABLE = "mfa_disable"
    EMAIL_CHANGE = "email_change"
    API_KEY_CREATE = "api_key_create"
    SENSITIVE_DATA_ACCESS = "sensitive_data_access"


class LoginActivity(Model):
    """
    Stores login activity for pattern analysis.
    """
    id = fields.IntField(pk=True)

    user = fields.ForeignKeyField("models.User", related_name="login_activities", on_delete=fields.CASCADE)

    # Login details
    ip_address = fields.CharField(max_length=45)
    user_agent = fields.CharField(max_length=500, null=True)

    # Device fingerprint (hashed)
    device_fingerprint = fields.CharField(max_length=64, null=True)

    # Parsed device info
    browser = fields.CharField(max_length=100, null=True)
    os = fields.CharField(max_length=100, null=True)
    device_type = fields.CharField(max_length=50, null=True)

    # Location (from IP geolocation)
    country = fields.CharField(max_length=100, null=True)
    country_code = fields.CharField(max_length=2, null=True)
    city = fields.CharField(max_length=100, null=True)
    latitude = fields.FloatField(null=True)
    longitude = fields.FloatField(null=True)

    # Risk assessment
    risk_level = fields.CharEnumField(RiskLevel, max_length=10, default=RiskLevel.LOW)
    risk_factors = fields.JSONField(default=list)

    # Status
    success = fields.BooleanField(default=True)
    suspicious = fields.BooleanField(default=False)
    user_notified = fields.BooleanField(default=False)

    created_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "login_activities"
        ordering = ["-created_at"]
        indexes = [
            ("user_id", "created_at"),
            ("user_id", "suspicious"),
        ]


class SecurityAlert(Model):
    """
    Security alerts for suspicious activities.
    """
    id = fields.IntField(pk=True)

    user = fields.ForeignKeyField("models.User", related_name="security_alerts", on_delete=fields.CASCADE)

    # Alert details
    alert_type = fields.CharField(max_length=50)
    title = fields.CharField(max_length=255)
    description = fields.TextField()
    risk_level = fields.CharEnumField(RiskLevel, max_length=10)

    # Related activity
    login_activity = fields.ForeignKeyField(
        "models.LoginActivity",
        related_name="alerts",
        null=True,
        on_delete=fields.SET_NULL,
    )

    # Context
    ip_address = fields.CharField(max_length=45, null=True)
    location = fields.CharField(max_length=255, null=True)
    device_info = fields.CharField(max_length=255, null=True)

    # Status
    is_resolved = fields.BooleanField(default=False)
    resolved_at = fields.DatetimeField(null=True)
    resolved_by = fields.ForeignKeyField(
        "models.User",
        related_name="resolved_alerts",
        null=True,
        on_delete=fields.SET_NULL,
    )
    resolution_notes = fields.TextField(null=True)

    created_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "security_alerts"
        ordering = ["-created_at"]


@dataclass
class RiskAssessment:
    """Result of risk assessment."""
    risk_level: RiskLevel
    risk_score: int  # 0-100
    risk_factors: list[str]
    is_suspicious: bool
    should_notify: bool
    should_require_mfa: bool
    should_block: bool


@dataclass
class DetectionConfig:
    """Configuration for suspicious activity detection."""
    # New device detection
    track_devices: bool = True
    new_device_risk_score: int = 30

    # Location anomaly detection
    track_locations: bool = True
    new_location_risk_score: int = 25
    impossible_travel_risk_score: int = 80
    max_travel_speed_kmh: float = 900  # Roughly plane speed

    # Time anomaly detection
    track_login_times: bool = True
    unusual_time_risk_score: int = 15
    unusual_hours: tuple = (0, 5)  # Midnight to 5 AM

    # Frequency detection
    rapid_login_threshold: int = 10  # Logins in window
    rapid_login_window_minutes: int = 5
    rapid_login_risk_score: int = 40

    # Risk thresholds
    notify_threshold: int = 40  # Score above which to notify user
    mfa_required_threshold: int = 60  # Score above which to require MFA
    block_threshold: int = 90  # Score above which to block

    # History
    history_days: int = 30  # Days of history to consider


class SuspiciousActivityDetector:
    """
    Detects suspicious login and account activity.

    Analyzes login patterns to detect:
    - New/unknown devices
    - New/unusual locations
    - Impossible travel (login from different locations too quickly)
    - Unusual login times
    - Rapid repeated logins
    """

    def __init__(self, config: Optional[DetectionConfig] = None):
        self.config = config or DetectionConfig()

    async def assess_login(
        self,
        user_id: int,
        ip_address: str,
        user_agent: str,
        device_fingerprint: Optional[str] = None,
        country: Optional[str] = None,
        country_code: Optional[str] = None,
        city: Optional[str] = None,
        latitude: Optional[float] = None,
        longitude: Optional[float] = None,
    ) -> RiskAssessment:
        """
        Assess the risk of a login attempt.

        Args:
            user_id: User ID attempting login
            ip_address: Client IP address
            user_agent: Client user agent string
            device_fingerprint: Optional device fingerprint hash
            country, city, latitude, longitude: Geolocation data

        Returns:
            RiskAssessment with risk level and factors
        """
        risk_score = 0
        risk_factors = []

        # Get recent login history
        history = await self._get_login_history(user_id)

        # Check for new device
        if self.config.track_devices and device_fingerprint:
            known_devices = {h.device_fingerprint for h in history if h.device_fingerprint}
            if device_fingerprint not in known_devices:
                risk_score += self.config.new_device_risk_score
                risk_factors.append("new_device")
                logger.debug(f"New device detected for user {user_id}")

        # Check for new location
        if self.config.track_locations and country_code:
            known_countries = {h.country_code for h in history if h.country_code}
            if country_code not in known_countries:
                risk_score += self.config.new_location_risk_score
                risk_factors.append("new_location")
                logger.debug(f"New location detected for user {user_id}: {country}")

        # Check for impossible travel
        if self.config.track_locations and latitude and longitude and history:
            travel_risk = await self._check_impossible_travel(
                history, latitude, longitude
            )
            if travel_risk:
                risk_score += self.config.impossible_travel_risk_score
                risk_factors.append("impossible_travel")
                logger.warning(f"Impossible travel detected for user {user_id}")

        # Check for unusual login time
        if self.config.track_login_times:
            current_hour = datetime.now(timezone.utc).hour
            if self.config.unusual_hours[0] <= current_hour < self.config.unusual_hours[1]:
                risk_score += self.config.unusual_time_risk_score
                risk_factors.append("unusual_time")

        # Check for rapid logins
        recent_count = await self._count_recent_logins(
            user_id,
            minutes=self.config.rapid_login_window_minutes,
        )
        if recent_count >= self.config.rapid_login_threshold:
            risk_score += self.config.rapid_login_risk_score
            risk_factors.append("rapid_logins")
            logger.debug(f"Rapid logins detected for user {user_id}: {recent_count}")

        # Determine risk level
        if risk_score >= 80:
            risk_level = RiskLevel.CRITICAL
        elif risk_score >= 60:
            risk_level = RiskLevel.HIGH
        elif risk_score >= 30:
            risk_level = RiskLevel.MEDIUM
        else:
            risk_level = RiskLevel.LOW

        return RiskAssessment(
            risk_level=risk_level,
            risk_score=min(100, risk_score),
            risk_factors=risk_factors,
            is_suspicious=risk_score >= self.config.notify_threshold,
            should_notify=risk_score >= self.config.notify_threshold,
            should_require_mfa=risk_score >= self.config.mfa_required_threshold,
            should_block=risk_score >= self.config.block_threshold,
        )

    async def record_login(
        self,
        user_id: int,
        ip_address: str,
        user_agent: str,
        success: bool,
        assessment: RiskAssessment,
        device_fingerprint: Optional[str] = None,
        browser: Optional[str] = None,
        os: Optional[str] = None,
        device_type: Optional[str] = None,
        country: Optional[str] = None,
        country_code: Optional[str] = None,
        city: Optional[str] = None,
        latitude: Optional[float] = None,
        longitude: Optional[float] = None,
    ) -> LoginActivity:
        """
        Record a login activity.

        Args:
            user_id: User ID
            Various login details and assessment

        Returns:
            Created LoginActivity record
        """
        activity = await LoginActivity.create(
            user_id=user_id,
            ip_address=ip_address,
            user_agent=user_agent[:500] if user_agent else None,
            device_fingerprint=device_fingerprint,
            browser=browser,
            os=os,
            device_type=device_type,
            country=country,
            country_code=country_code,
            city=city,
            latitude=latitude,
            longitude=longitude,
            success=success,
            risk_level=assessment.risk_level,
            risk_factors=assessment.risk_factors,
            suspicious=assessment.is_suspicious,
        )

        # Create alert and notify if suspicious
        if assessment.should_notify and success:
            await self._create_alert_and_notify(user_id, activity, assessment)

        return activity

    async def _get_login_history(
        self,
        user_id: int,
        days: Optional[int] = None,
    ) -> list[LoginActivity]:
        """Get recent login history for a user."""
        days = days or self.config.history_days
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)

        return await LoginActivity.filter(
            user_id=user_id,
            success=True,
            created_at__gte=cutoff,
        ).order_by("-created_at").limit(100)

    async def _count_recent_logins(
        self,
        user_id: int,
        minutes: int,
    ) -> int:
        """Count recent login attempts."""
        cutoff = datetime.now(timezone.utc) - timedelta(minutes=minutes)

        return await LoginActivity.filter(
            user_id=user_id,
            created_at__gte=cutoff,
        ).count()

    async def _check_impossible_travel(
        self,
        history: list[LoginActivity],
        new_lat: float,
        new_lon: float,
    ) -> bool:
        """
        Check if travel from last known location is physically impossible.

        Uses haversine formula to calculate distance.
        """
        if not history:
            return False

        # Get most recent login with location
        last_with_location = None
        for h in history:
            if h.latitude and h.longitude:
                last_with_location = h
                break

        if not last_with_location:
            return False

        # Calculate distance (haversine formula)
        from math import radians, sin, cos, sqrt, atan2

        R = 6371  # Earth's radius in km

        lat1 = radians(last_with_location.latitude)
        lat2 = radians(new_lat)
        dlat = radians(new_lat - last_with_location.latitude)
        dlon = radians(new_lon - last_with_location.longitude)

        a = sin(dlat/2)**2 + cos(lat1) * cos(lat2) * sin(dlon/2)**2
        c = 2 * atan2(sqrt(a), sqrt(1-a))
        distance_km = R * c

        # Calculate time difference
        time_diff = datetime.now(timezone.utc) - last_with_location.created_at
        hours = time_diff.total_seconds() / 3600

        if hours <= 0:
            hours = 0.1  # Minimum 6 minutes

        # Calculate required speed
        required_speed = distance_km / hours

        return required_speed > self.config.max_travel_speed_kmh

    async def _create_alert_and_notify(
        self,
        user_id: int,
        activity: LoginActivity,
        assessment: RiskAssessment,
    ) -> None:
        """Create security alert and notify user."""
        # Build alert description
        factors_text = ", ".join(assessment.risk_factors)
        location_text = f"{activity.city}, {activity.country}" if activity.city else activity.country or "Unknown"

        alert = await SecurityAlert.create(
            user_id=user_id,
            alert_type="suspicious_login",
            title="Suspicious Login Detected",
            description=f"A login from an unusual location or device was detected. "
                        f"Risk factors: {factors_text}",
            risk_level=assessment.risk_level,
            login_activity=activity,
            ip_address=activity.ip_address,
            location=location_text,
            device_info=f"{activity.browser} on {activity.os}" if activity.browser else activity.user_agent[:100],
        )

        # Mark activity as notified
        activity.user_notified = True
        await activity.save()

        # Send notification
        try:
            await NotificationService.create(
                user_id=user_id,
                title="Suspicious Login Detected",
                message=f"We detected a login from {location_text} that looks unusual. "
                        f"If this wasn't you, please secure your account immediately.",
                notification_type=NotificationType.WARNING,
                priority=NotificationPriority.HIGH,
                category="security",
                action_url="/settings/security",
                action_text="Review Activity",
                data={
                    "alert_id": alert.id,
                    "risk_factors": assessment.risk_factors,
                },
            )
        except Exception as e:
            logger.warning(f"Failed to send suspicious activity notification: {e}")

    async def get_user_alerts(
        self,
        user_id: int,
        unresolved_only: bool = False,
        limit: int = 20,
    ) -> list[SecurityAlert]:
        """Get security alerts for a user."""
        query = SecurityAlert.filter(user_id=user_id)

        if unresolved_only:
            query = query.filter(is_resolved=False)

        return await query.order_by("-created_at").limit(limit)

    async def resolve_alert(
        self,
        alert_id: int,
        user_id: int,
        resolved_by_id: int,
        notes: Optional[str] = None,
    ) -> bool:
        """Mark a security alert as resolved."""
        alert = await SecurityAlert.get_or_none(id=alert_id, user_id=user_id)

        if not alert:
            return False

        alert.is_resolved = True
        alert.resolved_at = datetime.now(timezone.utc)
        alert.resolved_by_id = resolved_by_id
        alert.resolution_notes = notes
        await alert.save()

        return True


# Global instance
activity_detector = SuspiciousActivityDetector()
