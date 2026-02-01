# app/api/__init__.py
"""
API package.

This package contains API versioning and routing configuration.
"""

from fastapi import APIRouter

from app.api.v1 import api_v1_router as api_router_v1


# Main API router
api_router = APIRouter()

# Include versioned routers
api_router.include_router(api_router_v1, prefix="/v1")

