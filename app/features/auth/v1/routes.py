# app/features/auth/v1/routes.py

from fastapi import APIRouter
from app.features.auth.schemas import LoginRequest, RegisterRequest, RefreshTokenRequest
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
    tokens = await AuthService.login_user(email=payload.email, password=payload.password)
    return create_success_response(tokens.model_dump(), request_id=get_correlation_id())


@router.post("/refresh", summary="Refresh access token")
async def refresh(payload: RefreshTokenRequest):
    tokens = await AuthService.refresh_tokens(refresh_token=payload.refresh_token)
    return create_success_response(tokens.model_dump(), request_id=get_correlation_id())
