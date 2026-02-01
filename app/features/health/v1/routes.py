# app/features/health/v1/routes.py

from fastapi import APIRouter
from app.core.settings_factory import get_settings
from app.utils.response import create_success_response

router = APIRouter()

settings = get_settings()


@router.get("/", summary="Health check")
async def health_check():
    return create_success_response(
        {
            "status": "ok",
            "environment": settings.environment,
            "version": settings.app_version,
        }
    )
