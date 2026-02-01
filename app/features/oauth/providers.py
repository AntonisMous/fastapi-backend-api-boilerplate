# app/features/oauth/providers.py
"""
OAuth2 provider implementations.

Supports Google, GitHub, and Microsoft OAuth2 flows.
"""

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional
from urllib.parse import urlencode

import httpx

from app.features.oauth.model import OAuthProvider

logger = logging.getLogger(__name__)


@dataclass
class OAuthUserInfo:
    """Normalized user info from OAuth provider."""
    provider: OAuthProvider
    provider_user_id: str
    email: str
    name: Optional[str] = None
    avatar_url: Optional[str] = None
    raw_data: Optional[dict] = None


@dataclass
class OAuthTokens:
    """OAuth tokens from provider."""
    access_token: str
    refresh_token: Optional[str] = None
    expires_in: Optional[int] = None
    token_type: str = "Bearer"
    scope: Optional[str] = None


class OAuthProviderBase(ABC):
    """Base class for OAuth2 providers."""

    provider: OAuthProvider
    authorize_url: str
    token_url: str
    userinfo_url: str
    default_scopes: list[str]

    def __init__(
        self,
        client_id: str,
        client_secret: str,
        redirect_uri: str,
    ):
        self.client_id = client_id
        self.client_secret = client_secret
        self.redirect_uri = redirect_uri

    def get_authorization_url(
        self,
        state: str,
        scopes: Optional[list[str]] = None,
    ) -> str:
        """Generate the authorization URL for the OAuth flow."""
        params = {
            "client_id": self.client_id,
            "redirect_uri": self.redirect_uri,
            "response_type": "code",
            "state": state,
            "scope": " ".join(scopes or self.default_scopes),
        }
        params.update(self._extra_authorize_params())
        return f"{self.authorize_url}?{urlencode(params)}"

    def _extra_authorize_params(self) -> dict:
        """Override for provider-specific authorize params."""
        return {}

    async def exchange_code(self, code: str) -> OAuthTokens:
        """Exchange authorization code for access tokens."""
        data = {
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "code": code,
            "redirect_uri": self.redirect_uri,
            "grant_type": "authorization_code",
        }

        async with httpx.AsyncClient() as client:
            response = await client.post(
                self.token_url,
                data=data,
                headers={"Accept": "application/json"},
            )

            if response.status_code != 200:
                logger.error(f"Token exchange failed: {response.text}")
                raise OAuthError(f"Failed to exchange code: {response.status_code}")

            token_data = response.json()

            # Handle error response
            if "error" in token_data:
                raise OAuthError(token_data.get("error_description", token_data["error"]))

            return OAuthTokens(
                access_token=token_data["access_token"],
                refresh_token=token_data.get("refresh_token"),
                expires_in=token_data.get("expires_in"),
                token_type=token_data.get("token_type", "Bearer"),
                scope=token_data.get("scope"),
            )

    @abstractmethod
    async def get_user_info(self, access_token: str) -> OAuthUserInfo:
        """Fetch user info from the provider."""
        pass

    async def refresh_access_token(self, refresh_token: str) -> OAuthTokens:
        """Refresh the access token using refresh token."""
        data = {
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        }

        async with httpx.AsyncClient() as client:
            response = await client.post(
                self.token_url,
                data=data,
                headers={"Accept": "application/json"},
            )

            if response.status_code != 200:
                raise OAuthError(f"Failed to refresh token: {response.status_code}")

            token_data = response.json()
            return OAuthTokens(
                access_token=token_data["access_token"],
                refresh_token=token_data.get("refresh_token", refresh_token),
                expires_in=token_data.get("expires_in"),
                token_type=token_data.get("token_type", "Bearer"),
            )


class GoogleOAuthProvider(OAuthProviderBase):
    """Google OAuth2 provider."""

    provider = OAuthProvider.GOOGLE
    authorize_url = "https://accounts.google.com/o/oauth2/v2/auth"
    token_url = "https://oauth2.googleapis.com/token"
    userinfo_url = "https://www.googleapis.com/oauth2/v2/userinfo"
    default_scopes = ["openid", "email", "profile"]

    def _extra_authorize_params(self) -> dict:
        return {
            "access_type": "offline",  # Get refresh token
            "prompt": "consent",  # Always show consent screen for refresh token
        }

    async def get_user_info(self, access_token: str) -> OAuthUserInfo:
        """Fetch user info from Google."""
        async with httpx.AsyncClient() as client:
            response = await client.get(
                self.userinfo_url,
                headers={"Authorization": f"Bearer {access_token}"},
            )

            if response.status_code != 200:
                raise OAuthError(f"Failed to get user info: {response.status_code}")

            data = response.json()

            return OAuthUserInfo(
                provider=self.provider,
                provider_user_id=data["id"],
                email=data["email"],
                name=data.get("name"),
                avatar_url=data.get("picture"),
                raw_data=data,
            )


class GitHubOAuthProvider(OAuthProviderBase):
    """GitHub OAuth2 provider."""

    provider = OAuthProvider.GITHUB
    authorize_url = "https://github.com/login/oauth/authorize"
    token_url = "https://github.com/login/oauth/access_token"
    userinfo_url = "https://api.github.com/user"
    emails_url = "https://api.github.com/user/emails"
    default_scopes = ["read:user", "user:email"]

    async def get_user_info(self, access_token: str) -> OAuthUserInfo:
        """Fetch user info from GitHub."""
        async with httpx.AsyncClient() as client:
            # Get basic user info
            response = await client.get(
                self.userinfo_url,
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Accept": "application/vnd.github.v3+json",
                },
            )

            if response.status_code != 200:
                raise OAuthError(f"Failed to get user info: {response.status_code}")

            data = response.json()

            # GitHub may not return email in user endpoint, need to fetch separately
            email = data.get("email")
            if not email:
                email = await self._get_primary_email(client, access_token)

            return OAuthUserInfo(
                provider=self.provider,
                provider_user_id=str(data["id"]),
                email=email,
                name=data.get("name") or data.get("login"),
                avatar_url=data.get("avatar_url"),
                raw_data=data,
            )

    async def _get_primary_email(self, client: httpx.AsyncClient, access_token: str) -> str:
        """Get the user's primary email from GitHub."""
        response = await client.get(
            self.emails_url,
            headers={
                "Authorization": f"Bearer {access_token}",
                "Accept": "application/vnd.github.v3+json",
            },
        )

        if response.status_code != 200:
            raise OAuthError("Failed to get user emails")

        emails = response.json()

        # Find primary email
        for email_data in emails:
            if email_data.get("primary") and email_data.get("verified"):
                return email_data["email"]

        # Fallback to first verified email
        for email_data in emails:
            if email_data.get("verified"):
                return email_data["email"]

        raise OAuthError("No verified email found")


class MicrosoftOAuthProvider(OAuthProviderBase):
    """Microsoft OAuth2 provider (Azure AD)."""

    provider = OAuthProvider.MICROSOFT
    authorize_url = "https://login.microsoftonline.com/common/oauth2/v2.0/authorize"
    token_url = "https://login.microsoftonline.com/common/oauth2/v2.0/token"
    userinfo_url = "https://graph.microsoft.com/v1.0/me"
    default_scopes = ["openid", "email", "profile", "User.Read"]

    def _extra_authorize_params(self) -> dict:
        return {
            "response_mode": "query",
        }

    async def get_user_info(self, access_token: str) -> OAuthUserInfo:
        """Fetch user info from Microsoft Graph."""
        async with httpx.AsyncClient() as client:
            response = await client.get(
                self.userinfo_url,
                headers={"Authorization": f"Bearer {access_token}"},
            )

            if response.status_code != 200:
                raise OAuthError(f"Failed to get user info: {response.status_code}")

            data = response.json()

            # Microsoft uses 'id' as the unique identifier
            # Email might be in 'mail' or 'userPrincipalName'
            email = data.get("mail") or data.get("userPrincipalName")
            if not email:
                raise OAuthError("No email found in Microsoft profile")

            return OAuthUserInfo(
                provider=self.provider,
                provider_user_id=data["id"],
                email=email,
                name=data.get("displayName"),
                avatar_url=None,  # Microsoft Graph requires separate call for photo
                raw_data=data,
            )


class OAuthError(Exception):
    """OAuth-related error."""
    pass


def get_oauth_provider(
    provider: OAuthProvider,
    client_id: str,
    client_secret: str,
    redirect_uri: str,
) -> OAuthProviderBase:
    """Factory function to get the appropriate OAuth provider."""
    providers = {
        OAuthProvider.GOOGLE: GoogleOAuthProvider,
        OAuthProvider.GITHUB: GitHubOAuthProvider,
        OAuthProvider.MICROSOFT: MicrosoftOAuthProvider,
    }

    provider_class = providers.get(provider)
    if not provider_class:
        raise ValueError(f"Unsupported OAuth provider: {provider}")

    return provider_class(
        client_id=client_id,
        client_secret=client_secret,
        redirect_uri=redirect_uri,
    )
