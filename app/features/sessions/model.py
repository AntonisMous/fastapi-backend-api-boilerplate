# app/features/sessions/model.py
"""
Session management models.
"""

from tortoise import fields
from tortoise.models import Model


class UserSession(Model):
    """
    Tracks active user sessions.

    Each login creates a new session that can be individually revoked.
    Stores device and location info for security monitoring.
    """
    id = fields.IntField(pk=True)

    # Link to user
    user = fields.ForeignKeyField("models.User", related_name="sessions", on_delete=fields.CASCADE)

    # Session identifier (stored in JWT, used for revocation)
    session_id = fields.CharField(max_length=64, unique=True, index=True)

    # Refresh token hash (for token revocation)
    refresh_token_hash = fields.CharField(max_length=128, null=True)

    # Device info
    device_name = fields.CharField(max_length=255, null=True)  # e.g., "Chrome on Windows"
    device_type = fields.CharField(max_length=50, null=True)  # e.g., "desktop", "mobile", "tablet"
    browser = fields.CharField(max_length=100, null=True)
    os = fields.CharField(max_length=100, null=True)

    # Location info (from IP)
    ip_address = fields.CharField(max_length=45, null=True)  # IPv6 can be 45 chars
    location = fields.CharField(max_length=255, null=True)  # e.g., "San Francisco, CA, US"
    country_code = fields.CharField(max_length=2, null=True)

    # Session state
    is_active = fields.BooleanField(default=True)
    is_current = fields.BooleanField(default=False)  # Marked by the requesting session

    # Timestamps
    created_at = fields.DatetimeField(auto_now_add=True)
    last_active_at = fields.DatetimeField(auto_now=True)
    expires_at = fields.DatetimeField()
    revoked_at = fields.DatetimeField(null=True)

    class Meta:
        table = "user_sessions"
        indexes = [
            ("user_id", "is_active"),
        ]

    def __str__(self):
        return f"Session({self.session_id[:8]}... - {self.device_name})"
