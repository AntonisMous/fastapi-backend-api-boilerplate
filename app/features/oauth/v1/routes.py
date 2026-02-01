# app/features/oauth/v1/routes.py
"""
OAuth2/Social Login API endpoints.
"""

from typing import Optional

from fastapi import APIRouter, Depends, Query

from app.core.config import get_settings
from app.core.context import get_correlation_id
from app.dependencies.auth import get_current_active_user
from app.features.oauth.model import OAuthProvider
from app.features.oauth.schemas import (
    AvailableProvidersResponse,
    LinkedAccountsResponse,
    OAuthAuthorizeResponse,
    OAuthCallbackResponse,
    UnlinkAccountRequest,
)
from app.features.oauth.service import OAuthService
from app.features.users.model import User
from app.utils.response import create_success_response

router = APIRouter()


@router.get("/providers", summary="Get available OAuth providers")
async def get_available_providers() -> AvailableProvidersResponse:
    """
    Get list of configured OAuth providers.

    Returns only providers that have client credentials configured.
    """
    settings = get_settings()
    providers = []

    if settings.google_client_id and settings.google_client_secret:
        providers.append("google")

    if settings.github_client_id and settings.github_client_secret:
        providers.append("github")

    if settings.microsoft_client_id and settings.microsoft_client_secret:
        providers.append("microsoft")

    return AvailableProvidersResponse(providers=providers)


@router.get("/authorize/{provider}", summary="Get OAuth authorization URL")
async def authorize(
    provider: OAuthProvider,
    redirect_uri: Optional[str] = Query(None, description="Client redirect URI after auth"),
) -> OAuthAuthorizeResponse:
    """
    Start OAuth authentication flow.

    Returns the authorization URL to redirect the user to the OAuth provider.
    The state token should be stored client-side and verified on callback.
    """
    auth_url, state = await OAuthService.get_authorization_url(
        provider=provider,
        redirect_uri=redirect_uri,
        action="login",
    )

    return OAuthAuthorizeResponse(
        authorization_url=auth_url,
        state=state,
    )


@router.get("/callback/{provider}", summary="Handle OAuth callback")
async def callback(
    provider: OAuthProvider,
    code: str = Query(..., description="Authorization code from provider"),
    state: str = Query(..., description="State token for verification"),
) -> OAuthCallbackResponse:
    """
    Handle OAuth callback from provider.

    Exchanges the authorization code for tokens, creates/links user account,
    and returns JWT tokens for authentication.
    """
    tokens, redirect_uri, is_new_user = await OAuthService.handle_callback(
        provider=provider,
        code=code,
        state=state,
    )

    return OAuthCallbackResponse(
        access_token=tokens.access_token,
        refresh_token=tokens.refresh_token,
        is_new_user=is_new_user,
        redirect_uri=redirect_uri,
    )


@router.get("/link/{provider}", summary="Link OAuth account to current user")
async def link_account(
    provider: OAuthProvider,
    redirect_uri: Optional[str] = Query(None, description="Client redirect URI after linking"),
    current_user: User = Depends(get_current_active_user),
) -> OAuthAuthorizeResponse:
    """
    Start OAuth flow to link a social account to the current user.

    Requires authentication. The OAuth account will be linked to the
    authenticated user's account.
    """
    auth_url, state = await OAuthService.get_authorization_url(
        provider=provider,
        redirect_uri=redirect_uri,
        action="link",
        user_id=current_user.id,
    )

    return OAuthAuthorizeResponse(
        authorization_url=auth_url,
        state=state,
    )


@router.get("/accounts", summary="Get linked social accounts")
async def get_linked_accounts(
    current_user: User = Depends(get_current_active_user),
):
    """
    Get all social accounts linked to the current user.
    """
    accounts = await OAuthService.get_linked_accounts(current_user.id)

    return create_success_response(
        {"accounts": accounts},
        request_id=get_correlation_id(),
    )


@router.delete("/accounts/{provider}", summary="Unlink social account")
async def unlink_account(
    provider: OAuthProvider,
    current_user: User = Depends(get_current_active_user),
):
    """
    Unlink a social account from the current user.

    Will fail if:
    - The user has no password set AND this is their only linked account
    - The account is not linked to the user
    """
    success = await OAuthService.unlink_account(current_user.id, provider)

    return create_success_response(
        {
            "message": f"Successfully unlinked {provider.value} account" if success else "Account not found",
            "success": success,
        },
        request_id=get_correlation_id(),
    )
