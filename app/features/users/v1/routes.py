# app/features/users/v1/routes.py

from fastapi import APIRouter, Depends
from app.dependencies.auth import get_current_user, get_current_superuser
from app.features.users.model import User
from app.features.users.schemas import UserOut, UserUpdate
from app.features.users.service import UserService
from app.utils.response import create_success_response
from app.utils.pagination import PageParams

router = APIRouter()


@router.get("/me", response_model=None, summary="Get current user")
async def get_me(current_user: User = Depends(get_current_user)):
    """Get the current authenticated user's profile."""
    user_data = await UserService.get_current_user(current_user)
    return create_success_response(user_data)


@router.get("/", summary="List users")
async def list_users(
    params: PageParams = Depends(),
    current_user: User = Depends(get_current_superuser),
):
    """List all users (admin only)."""
    return await UserService.list_users(params)


@router.put("/{user_id}", summary="Update a user")
async def update_user(
    user_id: int,
    user_update: UserUpdate,
    current_user: User = Depends(get_current_superuser),
):
    """Update a user by ID (admin only)."""
    user_data = await UserService.update_user(user_id, user_update)
    return create_success_response(user_data)


@router.delete("/{user_id}", summary="Deactivate a user")
async def deactivate_user(
    user_id: int,
    current_user: User = Depends(get_current_superuser),
):
    """Deactivate a user by ID (admin only)."""
    user_data = await UserService.deactivate_user(user_id)
    return create_success_response(user_data)
