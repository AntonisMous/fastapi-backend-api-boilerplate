# app/features/oauth/__init__.py
"""
OAuth2/Social Login feature.

Supports Google, GitHub, and Microsoft OAuth2 authentication.
"""

from app.features.oauth.model import OAuthProvider, SocialAccount, OAuthState
from app.features.oauth.service import OAuthService

__all__ = [
    "OAuthProvider",
    "SocialAccount",
    "OAuthState",
    "OAuthService",
]
