"""
Main application module.
"""

from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.utils import get_openapi

from app.api import api_router
from app.api.v1.version import API_DESCRIPTION, API_VERSION_INFO
from app.core.settings_factory import get_settings
from app.core.custom_logger import get_logger
from app.core.db import init_db, close_db, ping_db
from app.middleware.correlation import add_correlation_id_middleware
from app.middleware.error_handlers import register_exception_handlers
from app.middleware.rate_limiting import add_rate_limit_middleware
from app.utils.response import create_success_response

# Load settings
settings = get_settings()

# Setup logger
logger = get_logger(__name__)

logger.info(f"Starting application in {settings.environment} environment")
logger.info(f"Debug mode: {settings.debug}")
logger.info(f"Testing mode: {settings.testing}")


async def startup_services():
    """
    Perform all startup service initializations.
    """
    logger.info("Initializing services...")
    await init_db()
    await ping_db()
    logger.info("All services initialized successfully.")

async def shutdown_services():
    """
    Perform shut down to all services
    """
    logger.info("Shutting down services...")
    await close_db()
    logger.info("All services are shut down successfully.")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Lifespan context manager for startup and shutdown events.
    """
    logger.info("Starting up...")
    await startup_services()
    yield
    logger.info("Shutting down...")
    await shutdown_services()


def custom_openapi(app: FastAPI):
    """
    Generate custom OpenAPI schema with version-specific information.
    """
    if app.openapi_schema:
        return app.openapi_schema

    openapi_schema = get_openapi(
        title=API_VERSION_INFO["title"],
        version=API_VERSION_INFO["version"],
        description=API_DESCRIPTION,
        routes=app.routes,
    )

    app.openapi_schema = openapi_schema
    return app.openapi_schema


def create_application() -> FastAPI:
    """
    Create and configure the FastAPI application.
    """
    application = FastAPI(
        title=settings.app_name,
        description=settings.app_description,
        version=settings.app_version,
        debug=settings.debug,
        lifespan=lifespan,
    )

    # Middlewares
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_hosts,
        allow_credentials=settings.allow_credentials,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    add_rate_limit_middleware(application)
    add_correlation_id_middleware(application)
    register_exception_handlers(application)

    # Routers
    application.include_router(api_router, prefix=settings.api_prefix)

    return application


# Create the FastAPI app
app = create_application()

# Attach custom OpenAPI schema
app.openapi = lambda: custom_openapi(app)


@app.get("/", tags=["Root"])
async def root():
    """
    Root endpoint.
    """
    return create_success_response(
        {
            "name": settings.app_name,
            "description": settings.app_description,
            "version": settings.app_version,
            "docs_url": "/docs",
        }
    )
