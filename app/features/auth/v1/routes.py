# app/features/auth/v1/routes.py

from fastapi import APIRouter
from app.features.auth.schemas import (
    LoginRequest,
    LoginResponse,
    MFAVerifyRequest,
    RegisterRequest,
    RefreshTokenRequest,
    TokenPair,
)
from app.features.auth.service import AuthService
from app.utils.response import create_success_response
from app.core.context import get_correlation_id

router = APIRouter()


@router.post("/register", summary="Register a new user")
async def register(payload: RegisterRequest):
    tokens = await AuthService.register_user(
        email=payload.email,
        password=payload.password,
        tenant_name=payload.tenant_name,
    )
    return create_success_response(tokens.model_dump(), request_id=get_correlation_id())


@router.post("/login", summary="Login user and get tokens")
async def login(payload: LoginRequest):
    """
    Login with email and password.

    If MFA is enabled, returns `mfa_required=true` with a temporary `mfa_token`.
    Use the /auth/mfa/verify endpoint to complete login with the MFA code.

    If MFA is not enabled, returns access and refresh tokens directly.
    """
    result = await AuthService.login_user(email=payload.email, password=payload.password)
    return create_success_response(result.model_dump(), request_id=get_correlation_id())


@router.post("/mfa/verify", summary="Verify MFA code and complete login")
async def verify_mfa(payload: MFAVerifyRequest):
    """
    Complete login by verifying MFA code.

    After a successful login that requires MFA, use the `mfa_token` returned
    along with a TOTP code or backup code to get access tokens.
    """
    tokens = await AuthService.verify_mfa_and_login(
        mfa_token=payload.mfa_token,
        code=payload.code,
    )
    return create_success_response(tokens.model_dump(), request_id=get_correlation_id())


@router.post("/refresh", summary="Refresh access token")
async def refresh(payload: RefreshTokenRequest):
    tokens = await AuthService.refresh_tokens(refresh_token=payload.refresh_token)
    return create_success_response(tokens.model_dump(), request_id=get_correlation_id())
