# app/features/oauth/service.py
"""
OAuth2/Social Login service.

Handles the OAuth flow, user creation, and account linking.
"""

import logging
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import HTTPException, status
from tortoise.transactions import in_transaction

from app.core.config import get_settings
from app.core.security import create_access_token, create_refresh_token
from app.features.auth.schemas import TokenPair
from app.features.oauth.model import OAuthProvider, OAuthState, SocialAccount
from app.features.oauth.providers import (
    OAuthError,
    OAuthProviderBase,
    OAuthTokens,
    OAuthUserInfo,
    get_oauth_provider,
)
from app.features.tenants.service import TenantService
from app.features.users.model import User

logger = logging.getLogger(__name__)

# State token validity period
STATE_EXPIRY_MINUTES = 10


class OAuthService:
    """Service for handling OAuth2 authentication flows."""

    @staticmethod
    def _get_provider_config(provider: OAuthProvider) -> tuple[str, str, str]:
        """Get OAuth provider configuration from settings."""
        settings = get_settings()

        configs = {
            OAuthProvider.GOOGLE: (
                settings.google_client_id,
                settings.google_client_secret,
                settings.google_redirect_uri,
            ),
            OAuthProvider.GITHUB: (
                settings.github_client_id,
                settings.github_client_secret,
                settings.github_redirect_uri,
            ),
            OAuthProvider.MICROSOFT: (
                settings.microsoft_client_id,
                settings.microsoft_client_secret,
                settings.microsoft_redirect_uri,
            ),
        }

        config = configs.get(provider)
        if not config or not config[0] or not config[1]:
            raise HTTPException(
                status_code=status.HTTP_501_NOT_IMPLEMENTED,
                detail=f"OAuth provider {provider.value} is not configured",
            )

        return config

    @staticmethod
    def _get_provider(provider: OAuthProvider) -> OAuthProviderBase:
        """Get configured OAuth provider instance."""
        client_id, client_secret, redirect_uri = OAuthService._get_provider_config(provider)
        return get_oauth_provider(
            provider=provider,
            client_id=client_id,
            client_secret=client_secret,
            redirect_uri=redirect_uri,
        )

    @staticmethod
    async def get_authorization_url(
        provider: OAuthProvider,
        redirect_uri: Optional[str] = None,
        action: str = "login",
        user_id: Optional[int] = None,
    ) -> tuple[str, str]:
        """
        Generate authorization URL for OAuth flow.

        Args:
            provider: The OAuth provider to use
            redirect_uri: Where to redirect after auth (client-side)
            action: "login" for sign in, "link" for account linking
            user_id: User ID for account linking

        Returns:
            Tuple of (authorization_url, state_token)
        """
        oauth_provider = OAuthService._get_provider(provider)

        # Generate cryptographically secure state token
        state = secrets.token_urlsafe(32)

        # Store state in database for verification
        expires_at = datetime.now(timezone.utc) + timedelta(minutes=STATE_EXPIRY_MINUTES)
        await OAuthState.create(
            state=state,
            provider=provider,
            redirect_uri=redirect_uri,
            action=action,
            user_id=user_id,
            expires_at=expires_at,
        )

        # Generate authorization URL
        auth_url = oauth_provider.get_authorization_url(state=state)

        return auth_url, state

    @staticmethod
    async def handle_callback(
        provider: OAuthProvider,
        code: str,
        state: str,
    ) -> tuple[TokenPair, Optional[str], bool]:
        """
        Handle OAuth callback and authenticate/register user.

        Args:
            provider: The OAuth provider
            code: Authorization code from provider
            state: State token for CSRF verification

        Returns:
            Tuple of (tokens, redirect_uri, is_new_user)
        """
        # Verify state token
        oauth_state = await OAuthState.get_or_none(state=state, provider=provider)

        if not oauth_state:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid or expired state token",
            )

        # Check expiration
        if oauth_state.expires_at < datetime.now(timezone.utc):
            await oauth_state.delete()
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="State token has expired",
            )

        redirect_uri = oauth_state.redirect_uri
        action = oauth_state.action
        linking_user_id = oauth_state.user_id

        # Delete state token (single use)
        await oauth_state.delete()

        # Exchange code for tokens
        oauth_provider = OAuthService._get_provider(provider)

        try:
            tokens = await oauth_provider.exchange_code(code)
            user_info = await oauth_provider.get_user_info(tokens.access_token)
        except OAuthError as e:
            logger.error(f"OAuth error for {provider.value}: {e}")
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(e),
            )

        # Handle based on action
        if action == "link" and linking_user_id:
            # Link social account to existing user
            return await OAuthService._link_account(
                user_id=linking_user_id,
                user_info=user_info,
                tokens=tokens,
                redirect_uri=redirect_uri,
            )
        else:
            # Login or register
            return await OAuthService._login_or_register(
                user_info=user_info,
                tokens=tokens,
                redirect_uri=redirect_uri,
            )

    @staticmethod
    async def _login_or_register(
        user_info: OAuthUserInfo,
        tokens: OAuthTokens,
        redirect_uri: Optional[str],
    ) -> tuple[TokenPair, Optional[str], bool]:
        """Login existing user or register new user via OAuth."""
        is_new_user = False

        async with in_transaction():
            # Check if social account already exists
            social_account = await SocialAccount.get_or_none(
                provider=user_info.provider,
                provider_user_id=user_info.provider_user_id,
            ).prefetch_related("user")

            if social_account:
                # Existing social account - update tokens and login
                user = social_account.user
                social_account.access_token = tokens.access_token
                social_account.refresh_token = tokens.refresh_token
                if tokens.expires_in:
                    social_account.token_expires_at = datetime.now(timezone.utc) + timedelta(
                        seconds=tokens.expires_in
                    )
                social_account.email = user_info.email
                social_account.name = user_info.name
                social_account.avatar_url = user_info.avatar_url
                social_account.raw_data = user_info.raw_data
                await social_account.save()

                logger.info(f"OAuth login for user {user.email} via {user_info.provider.value}")

            else:
                # Check if user exists with this email
                user = await User.get_or_none(email=user_info.email.lower())

                if user:
                    # Link social account to existing user
                    await OAuthService._create_social_account(user, user_info, tokens)
                    logger.info(
                        f"Linked {user_info.provider.value} account to existing user {user.email}"
                    )
                else:
                    # Create new user and social account
                    user = await OAuthService._create_oauth_user(user_info, tokens)
                    is_new_user = True
                    logger.info(
                        f"Created new user {user.email} via {user_info.provider.value}"
                    )

        # Generate JWT tokens
        access_token = create_access_token({"sub": str(user.id)})
        refresh_token = create_refresh_token({"sub": str(user.id)})

        return TokenPair(access_token=access_token, refresh_token=refresh_token), redirect_uri, is_new_user

    @staticmethod
    async def _link_account(
        user_id: int,
        user_info: OAuthUserInfo,
        tokens: OAuthTokens,
        redirect_uri: Optional[str],
    ) -> tuple[TokenPair, Optional[str], bool]:
        """Link a social account to an existing user."""
        user = await User.get_or_none(id=user_id)
        if not user:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="User not found",
            )

        # Check if this social account is already linked to another user
        existing = await SocialAccount.get_or_none(
            provider=user_info.provider,
            provider_user_id=user_info.provider_user_id,
        )
        if existing and existing.user_id != user_id:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"This {user_info.provider.value} account is already linked to another user",
            )

        # Check if user already has this provider linked
        user_social = await SocialAccount.get_or_none(
            user_id=user_id,
            provider=user_info.provider,
        )
        if user_social:
            # Update existing link
            user_social.provider_user_id = user_info.provider_user_id
            user_social.access_token = tokens.access_token
            user_social.refresh_token = tokens.refresh_token
            if tokens.expires_in:
                user_social.token_expires_at = datetime.now(timezone.utc) + timedelta(
                    seconds=tokens.expires_in
                )
            user_social.email = user_info.email
            user_social.name = user_info.name
            user_social.avatar_url = user_info.avatar_url
            user_social.raw_data = user_info.raw_data
            await user_social.save()
        else:
            # Create new link
            await OAuthService._create_social_account(user, user_info, tokens)

        logger.info(f"Linked {user_info.provider.value} account to user {user.email}")

        # Return new tokens
        access_token = create_access_token({"sub": str(user.id)})
        refresh_token = create_refresh_token({"sub": str(user.id)})

        return TokenPair(access_token=access_token, refresh_token=refresh_token), redirect_uri, False

    @staticmethod
    async def _create_oauth_user(user_info: OAuthUserInfo, tokens: OAuthTokens) -> User:
        """Create a new user from OAuth info."""
        # Create tenant for new user
        tenant = await TenantService.create_tenant(
            f"{user_info.name or user_info.email.split('@')[0]}'s Workspace"
        )

        # Create user without password (OAuth-only)
        user = await User.create(
            email=user_info.email.lower(),
            hashed_password="",  # No password for OAuth users
            is_active=True,
            tenant_id=tenant.id,
        )

        # Create social account link
        await OAuthService._create_social_account(user, user_info, tokens)

        return user

    @staticmethod
    async def _create_social_account(
        user: User,
        user_info: OAuthUserInfo,
        tokens: OAuthTokens,
    ) -> SocialAccount:
        """Create a social account record."""
        token_expires_at = None
        if tokens.expires_in:
            token_expires_at = datetime.now(timezone.utc) + timedelta(seconds=tokens.expires_in)

        return await SocialAccount.create(
            user=user,
            provider=user_info.provider,
            provider_user_id=user_info.provider_user_id,
            email=user_info.email,
            name=user_info.name,
            avatar_url=user_info.avatar_url,
            access_token=tokens.access_token,
            refresh_token=tokens.refresh_token,
            token_expires_at=token_expires_at,
            raw_data=user_info.raw_data,
        )

    @staticmethod
    async def get_linked_accounts(user_id: int) -> list[dict]:
        """Get all social accounts linked to a user."""
        accounts = await SocialAccount.filter(user_id=user_id).all()
        return [
            {
                "provider": acc.provider.value,
                "email": acc.email,
                "name": acc.name,
                "avatar_url": acc.avatar_url,
                "linked_at": acc.created_at.isoformat(),
            }
            for acc in accounts
        ]

    @staticmethod
    async def unlink_account(user_id: int, provider: OAuthProvider) -> bool:
        """
        Unlink a social account from a user.

        Will not unlink if it's the user's only authentication method.
        """
        user = await User.get_or_none(id=user_id)
        if not user:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="User not found",
            )

        # Check if user has a password set (can still login without social)
        has_password = bool(user.hashed_password)

        # Count linked social accounts
        social_count = await SocialAccount.filter(user_id=user_id).count()

        # Don't allow unlinking if it's the only auth method
        if not has_password and social_count <= 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot unlink the only authentication method. Set a password first.",
            )

        # Delete the social account link
        deleted = await SocialAccount.filter(user_id=user_id, provider=provider).delete()

        return deleted > 0

    @staticmethod
    async def cleanup_expired_states() -> int:
        """Clean up expired OAuth state tokens."""
        deleted = await OAuthState.filter(
            expires_at__lt=datetime.now(timezone.utc)
        ).delete()
        return deleted
