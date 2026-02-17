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
from app.messaging import message_broker
from app.core.task_broadcaster import task_broadcaster
from app.core.websocket_manager import ws_manager, TaskUpdate
from app.middleware.correlation import add_correlation_id_middleware
from app.middleware.error_handlers import register_exception_handlers
from app.middleware.rate_limiting import add_rate_limit_middleware
from app.middleware.metrics import add_metrics_middleware
from app.middleware.security_headers import SecurityHeadersMiddleware, SecurityHeadersConfig
from app.observability.middleware import ObservabilityMiddleware
from app.observability.tracing import init_tracing
from app.observability.metrics import set_app_info
from app.utils.response import create_success_response

# Load settings
settings = get_settings()

# Setup logger
logger = get_logger(__name__)

logger.info(f"Starting application in {settings.environment} environment")
logger.info(f"Debug mode: {settings.debug}")
logger.info(f"Testing mode: {settings.testing}")


async def handle_task_update(data: dict):
    """Handle task update from Redis pub/sub and broadcast to WebSocket clients."""
    update = TaskUpdate(
        task_id=data["task_id"],
        status=data["status"],
        progress_current=data.get("progress_current", 0),
        progress_total=data.get("progress_total", 0),
        progress_percent=data.get("progress_percent"),
        progress_message=data.get("progress_message"),
        error_message=data.get("error_message"),
        result=data.get("result"),
    )
    await ws_manager.broadcast_task_update(update)


async def startup_services():
    """
    Perform all startup service initializations.
    """
    logger.info("Initializing services...")
    await init_db()
    await ping_db()
    await message_broker.connect()

    # Start task update broadcaster listener for WebSocket
    await task_broadcaster.connect()
    await task_broadcaster.start_listener(handle_task_update)

    logger.info("All services initialized successfully.")

async def shutdown_services():
    """
    Perform shut down to all services
    """
    logger.info("Shutting down services...")
    await task_broadcaster.disconnect()
    await message_broker.disconnect()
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

    # Initialize distributed tracing (OpenTelemetry)
    if getattr(settings, 'otel_enabled', False):
        init_tracing(application)
        logger.info("OpenTelemetry tracing initialized")

    # Set application info for metrics
    set_app_info(
        version=settings.app_version,
        environment=settings.environment,
    )

    # Middlewares (order matters - first added = last executed)
    # 1. CORS - Allow cross-origin requests
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_hosts,
        allow_credentials=settings.allow_credentials,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # 2. Security Headers - Add security-related HTTP headers
    security_config = SecurityHeadersConfig.api_profile()
    if settings.environment == "prod":
        security_config = SecurityHeadersConfig.strict_profile()
    application.add_middleware(SecurityHeadersMiddleware, config=security_config)

    # 3. Observability - Request tracking, metrics, profiling
    application.add_middleware(
        ObservabilityMiddleware,
        enable_metrics=True,
        enable_profiling=getattr(settings, 'profiling_enabled', True),
    )

    # 4. Rate limiting
    add_rate_limit_middleware(application)

    # 5. Correlation ID for request tracing
    add_correlation_id_middleware(application)

    # 6. Prometheus metrics collection
    add_metrics_middleware(application)

    # Register exception handlers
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
