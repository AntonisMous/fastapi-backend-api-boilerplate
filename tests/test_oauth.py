# tests/test_oauth.py
"""
Tests for OAuth2 social login functionality.
"""

import pytest
from unittest.mock import AsyncMock, patch, MagicMock
from httpx import AsyncClient


class TestOAuthAuthorization:
    """Tests for OAuth authorization URL generation."""

    @pytest.mark.asyncio
    async def test_get_google_auth_url(self, client: AsyncClient, init_db):
        """Test Google OAuth authorization URL generation."""
        response = await client.get("/api/v1/oauth/authorize/google")

        assert response.status_code == 200
        data = response.json()["data"]
        assert "authorization_url" in data
        assert "google" in data["authorization_url"].lower() or "accounts.google.com" in data["authorization_url"]
        assert "state" in data

    @pytest.mark.asyncio
    async def test_get_github_auth_url(self, client: AsyncClient, init_db):
        """Test GitHub OAuth authorization URL generation."""
        response = await client.get("/api/v1/oauth/authorize/github")

        assert response.status_code == 200
        data = response.json()["data"]
        assert "authorization_url" in data
        assert "state" in data

    @pytest.mark.asyncio
    async def test_get_microsoft_auth_url(self, client: AsyncClient, init_db):
        """Test Microsoft OAuth authorization URL generation."""
        response = await client.get("/api/v1/oauth/authorize/microsoft")

        assert response.status_code == 200
        data = response.json()["data"]
        assert "authorization_url" in data
        assert "state" in data

    @pytest.mark.asyncio
    async def test_invalid_provider(self, client: AsyncClient, init_db):
        """Test invalid OAuth provider returns error."""
        response = await client.get("/api/v1/oauth/authorize/invalid_provider")

        assert response.status_code == 400


class TestOAuthCallback:
    """Tests for OAuth callback handling."""

    @pytest.mark.asyncio
    async def test_callback_missing_code(self, client: AsyncClient, init_db):
        """Test callback without authorization code fails."""
        response = await client.get("/api/v1/oauth/callback/google?state=test_state")

        assert response.status_code == 400

    @pytest.mark.asyncio
    async def test_callback_missing_state(self, client: AsyncClient, init_db):
        """Test callback without state fails."""
        response = await client.get("/api/v1/oauth/callback/google?code=test_code")

        assert response.status_code == 400

    @pytest.mark.asyncio
    async def test_callback_invalid_state(self, client: AsyncClient, init_db):
        """Test callback with invalid state fails."""
        response = await client.get(
            "/api/v1/oauth/callback/google?code=test_code&state=invalid_state"
        )

        assert response.status_code in [400, 401]


class TestOAuthModels:
    """Tests for OAuth data models."""

    @pytest.mark.asyncio
    async def test_create_social_account(self, init_db, regular_user):
        """Test creating a social account linked to user."""
        from app.features.oauth.model import SocialAccount

        social_account = await SocialAccount.create(
            user=regular_user,
            provider="google",
            provider_user_id="google_123456",
            email="user@gmail.com",
            name="Test User",
        )

        assert social_account.id is not None
        assert social_account.provider == "google"
        assert social_account.provider_user_id == "google_123456"

    @pytest.mark.asyncio
    async def test_find_social_account_by_provider(self, init_db, regular_user):
        """Test finding social account by provider and ID."""
        from app.features.oauth.model import SocialAccount

        await SocialAccount.create(
            user=regular_user,
            provider="github",
            provider_user_id="github_789",
            email="user@github.com",
        )

        found = await SocialAccount.get_or_none(
            provider="github",
            provider_user_id="github_789",
        )

        assert found is not None
        assert found.user_id == regular_user.id

    @pytest.mark.asyncio
    async def test_oauth_state_creation(self, init_db):
        """Test OAuth state token creation and validation."""
        from app.features.oauth.model import OAuthState
        from datetime import datetime, timedelta, timezone

        state = await OAuthState.create(
            state_token="test_state_123",
            provider="google",
            redirect_uri="http://localhost:3000/callback",
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=10),
        )

        assert state.id is not None
        assert state.state_token == "test_state_123"

        # Verify we can retrieve it
        found = await OAuthState.get_or_none(state_token="test_state_123")
        assert found is not None


class TestOAuthProviders:
    """Tests for OAuth provider implementations."""

    @pytest.mark.asyncio
    async def test_google_provider_auth_url(self):
        """Test Google provider generates correct auth URL."""
        from app.features.oauth.providers import GoogleOAuthProvider

        provider = GoogleOAuthProvider()
        url, state = provider.get_authorization_url()

        assert "accounts.google.com" in url or "google" in url.lower()
        assert state is not None
        assert len(state) > 0

    @pytest.mark.asyncio
    async def test_github_provider_auth_url(self):
        """Test GitHub provider generates correct auth URL."""
        from app.features.oauth.providers import GitHubOAuthProvider

        provider = GitHubOAuthProvider()
        url, state = provider.get_authorization_url()

        assert "github.com" in url
        assert state is not None

    @pytest.mark.asyncio
    async def test_microsoft_provider_auth_url(self):
        """Test Microsoft provider generates correct auth URL."""
        from app.features.oauth.providers import MicrosoftOAuthProvider

        provider = MicrosoftOAuthProvider()
        url, state = provider.get_authorization_url()

        assert "microsoft" in url.lower() or "login.microsoftonline.com" in url
        assert state is not None
