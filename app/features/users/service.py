# app/features/users/service.py

from typing import Optional
from app.features.users.repository import UserRepository
from app.features.users.model import User
from app.features.users.schemas import UserUpdate
from app.utils.pagination import PageParams, paginate
from app.utils.response import create_paginated_response
from app.core.context import get_correlation_id


class UserService:
    @staticmethod
    async def get_current_user(user: User) -> dict:
        return {
            "id": user.id,
            "email": user.email,
            "is_active": user.is_active,
            "created_at": user.created_at,
            "updated_at": user.updated_at,
        }

    @staticmethod
    async def list_users(params: PageParams):
        users_queryset = UserRepository.list_users()
        page = await paginate(users_queryset, params)
        return create_paginated_response(page, request_id=get_correlation_id())

    @staticmethod
    async def update_user(user_id: int, user_update: UserUpdate) -> dict:
        user = await UserRepository.get_user_by_id(user_id)
        if not user:
            raise Exception("User not found")

        await UserRepository.update_user(user, **user_update.model_dump(exclude_unset=True))
        return {
            "id": user.id,
            "email": user.email,
            "is_active": user.is_active,
            "created_at": user.created_at,
            "updated_at": user.updated_at,
        }

    @staticmethod
    async def deactivate_user(user_id: int) -> dict:
        user = await UserRepository.get_user_by_id(user_id)
        if not user:
            raise Exception("User not found")

        await UserRepository.deactivate_user(user)
        return {
            "id": user.id,
            "email": user.email,
            "is_active": user.is_active,
            "created_at": user.created_at,
            "updated_at": user.updated_at,
        }
