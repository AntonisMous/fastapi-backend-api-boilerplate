# app/middleware/error_handlers.py
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from tortoise.exceptions import DoesNotExist, IntegrityError, OperationalError, ConfigurationError

from app.core.context import get_correlation_id
from app.core.custom_logger import get_logger
from app.core.exceptions import ApplicationException

logger = get_logger(__name__)


async def application_exception_handler(request: Request, exc: ApplicationException):
    logger.error(f"ApplicationException: {exc.detail}")

    content = {
        "detail": exc.detail,
        "correlation_id": get_correlation_id(),
    }

    if getattr(exc, "code", None):
        content["code"] = exc.code

    return JSONResponse(
        status_code=exc.status_code,
        content=content,
        headers=getattr(exc, "headers", None),
    )


async def validation_exception_handler(request: Request, exc: RequestValidationError):
    error_details = []
    for error in exc.errors():
        location = error.get("loc", [])
        if location and location[0] == "__root__":
            location = location[1:]

        field = ".".join(str(loc) for loc in location) if location else "unknown field"
        message = error.get("msg", "Unknown validation error")
        error_type = error.get("type", "unknown_error_type")

        error_details.append(
            {"field": field, "message": message, "error_type": error_type}
        )

    logger.error(f"Validation error: {error_details}")

    return JSONResponse(
        status_code=422,
        content={
            "detail": "Request validation error",
            "errors": error_details,
            "correlation_id": get_correlation_id(),
        },
    )


async def tortoise_does_not_exist_handler(request: Request, exc: DoesNotExist):
    logger.error(f"DoesNotExist: {str(exc)}")
    return JSONResponse(
        status_code=404,
        content={
            "detail": f"Resource not found: {str(exc)}",
            "correlation_id": get_correlation_id(),
        },
    )


async def tortoise_integrity_error_handler(request: Request, exc: IntegrityError):
    logger.error(f"IntegrityError: {str(exc)}")
    return JSONResponse(
        status_code=400,
        content={
            "detail": f"Database integrity error: {str(exc)}",
            "correlation_id": get_correlation_id(),
        },
    )


async def tortoise_operational_error_handler(request: Request, exc: OperationalError):
    logger.error(f"OperationalError: {str(exc)}")
    return JSONResponse(
        status_code=503,
        content={
            "detail": "Database operation failed, please try again later",
            "correlation_id": get_correlation_id(),
        },
    )


async def generic_exception_handler(request: Request, exc: Exception):
    logger.error(f"Unhandled exception: {str(exc)}")
    return JSONResponse(
        status_code=500,
        content={
            "detail": "Internal server error",
            "correlation_id": get_correlation_id(),
        },
    )

async def configuration_error_handler(request: Request, exc: ConfigurationError):
    logger.error(f"ConfigurationError: {str(exc)}")
    return JSONResponse(
        status_code=500,
        content={
            "detail": "Database configuration error",
            "correlation_id": get_correlation_id(),
        },
    )


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(ApplicationException, application_exception_handler)
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
    app.add_exception_handler(ValidationError, validation_exception_handler)
    app.add_exception_handler(DoesNotExist, tortoise_does_not_exist_handler)
    app.add_exception_handler(IntegrityError, tortoise_integrity_error_handler)
    app.add_exception_handler(OperationalError, tortoise_operational_error_handler)
    app.add_exception_handler(Exception, generic_exception_handler)
    app.add_exception_handler(ConfigurationError, configuration_error_handler)
