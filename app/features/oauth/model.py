# app/features/oauth/model.py
"""
OAuth2/Social Login models.
"""

from enum import Enum

from tortoise import fields
from tortoise.models import Model


class OAuthProvider(str, Enum):
    """Supported OAuth providers."""
    GOOGLE = "google"
    GITHUB = "github"
    MICROSOFT = "microsoft"


class SocialAccount(Model):
    """
    Links social/OAuth accounts to users.

    A user can have multiple social accounts linked (one per provider).
    """
    id = fields.IntField(pk=True)

    # Link to user
    user = fields.ForeignKeyField("models.User", related_name="social_accounts")

    # OAuth provider info
    provider = fields.CharEnumField(OAuthProvider, max_length=20)
    provider_user_id = fields.CharField(max_length=255)  # ID from the provider

    # User info from provider (cached)
    email = fields.CharField(max_length=255, null=True)
    name = fields.CharField(max_length=255, null=True)
    avatar_url = fields.CharField(max_length=500, null=True)

    # OAuth tokens (encrypted in production)
    access_token = fields.TextField(null=True)  # Current access token
    refresh_token = fields.TextField(null=True)  # For refreshing access
    token_expires_at = fields.DatetimeField(null=True)

    # Metadata
    raw_data = fields.JSONField(null=True)  # Raw user data from provider

    created_at = fields.DatetimeField(auto_now_add=True)
    updated_at = fields.DatetimeField(auto_now=True)

    class Meta:
        table = "social_accounts"
        unique_together = [("provider", "provider_user_id"), ("user_id", "provider")]

    def __str__(self):
        return f"{self.provider}:{self.provider_user_id}"


class OAuthState(Model):
    """
    Temporary storage for OAuth state tokens.

    Used to prevent CSRF attacks during the OAuth flow.
    State tokens are single-use and expire after a short time.
    """
    id = fields.IntField(pk=True)

    state = fields.CharField(max_length=64, unique=True, index=True)
    provider = fields.CharEnumField(OAuthProvider, max_length=20)

    # Optional: redirect URL after successful auth
    redirect_uri = fields.CharField(max_length=500, null=True)

    # Optional: action (login, link, etc.)
    action = fields.CharField(max_length=20, default="login")

    # Optional: user ID for account linking
    user_id = fields.IntField(null=True)

    # Expiration
    expires_at = fields.DatetimeField()

    created_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "oauth_states"

    def __str__(self):
        return f"{self.provider}:{self.state[:8]}..."
