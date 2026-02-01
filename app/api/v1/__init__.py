# app/api/v1/__init__.py

"""
API V1 Router.

This module gathers all feature routes under API version 1.
"""

from fastapi import APIRouter

from app.features.auth.v1.routes import router as auth_router
from app.features.users.v1.routes import router as user_router
from app.features.health.v1.routes import router as health_router
from app.features.items.v1.routes import router as items_router

api_v1_router = APIRouter()

# Include feature routers
api_v1_router.include_router(auth_router, prefix="/auth", tags=["Auth"])
api_v1_router.include_router(user_router, prefix="/users", tags=["Users"])
api_v1_router.include_router(health_router, prefix="/health", tags=["Health"])
api_v1_router.include_router(items_router, prefix="/items", tags=["Items"])
