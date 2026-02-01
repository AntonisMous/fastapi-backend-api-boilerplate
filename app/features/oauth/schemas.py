# app/features/oauth/schemas.py
"""
OAuth2/Social Login schemas.
"""

from typing import Optional

from pydantic import BaseModel, Field

from app.features.oauth.model import OAuthProvider


class OAuthAuthorizeRequest(BaseModel):
    """Request to start OAuth flow."""
    provider: OAuthProvider = Field(..., description="OAuth provider to use")
    redirect_uri: Optional[str] = Field(None, description="Client redirect URI after auth")


class OAuthAuthorizeResponse(BaseModel):
    """Response with authorization URL."""
    authorization_url: str = Field(..., description="URL to redirect user to")
    state: str = Field(..., description="State token for CSRF protection")


class OAuthCallbackRequest(BaseModel):
    """OAuth callback parameters."""
    code: str = Field(..., description="Authorization code from provider")
    state: str = Field(..., description="State token for verification")


class OAuthCallbackResponse(BaseModel):
    """Response after successful OAuth callback."""
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    is_new_user: bool = Field(..., description="Whether this is a new registration")
    redirect_uri: Optional[str] = Field(None, description="Client redirect URI")


class LinkedAccountResponse(BaseModel):
    """Response for a linked social account."""
    provider: str
    email: Optional[str]
    name: Optional[str]
    avatar_url: Optional[str]
    linked_at: str


class LinkedAccountsResponse(BaseModel):
    """Response with all linked accounts."""
    accounts: list[LinkedAccountResponse]


class UnlinkAccountRequest(BaseModel):
    """Request to unlink a social account."""
    provider: OAuthProvider


class AvailableProvidersResponse(BaseModel):
    """Response with available OAuth providers."""
    providers: list[str]
