# app/features/users/repository.py

from typing import Optional
from app.features.users.model import User
from tortoise.queryset import QuerySet

class UserRepository:
    @staticmethod
    async def get_user_by_id(user_id: int) -> Optional[User]:
        return await User.get_or_none(id=user_id)

    @staticmethod
    async def get_user_by_email(email: str) -> Optional[User]:
        return await User.get_or_none(email=email.lower())

    @staticmethod
    def list_users() -> QuerySet[User]:
        return User.all()

    @staticmethod
    async def update_user(user: User, **fields) -> User:
        for attr, value in fields.items():
            if value is not None:
                setattr(user, attr, value)
        await user.save()
        return user

    @staticmethod
    async def deactivate_user(user: User) -> User:
        user.is_active = False
        await user.save()
        return user
