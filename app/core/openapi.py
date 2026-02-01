# app/core/openapi.py
from fastapi.openapi.utils import get_openapi

from app.core.schemas import ErrorResponse, ValidationErrorResponse


def custom_openapi(app):
    if app.openapi_schema:
        return app.openapi_schema

    openapi_schema = get_openapi(
        title=app.title,
        version=app.version,
        description=app.description,
        routes=app.routes,
    )

    components = openapi_schema.setdefault("components", {})
    schemas = components.setdefault("schemas", {})

    schemas["ErrorResponse"] = ErrorResponse.schema()
    schemas["ValidationErrorResponse"] = ValidationErrorResponse.schema()

    responses = {
        "404": {
            "description": "Resource not found",
            "content": {
                "application/json": {
                    "schema": {"$ref": "#/components/schemas/ErrorResponse"},
                    "example": {
                        "detail": "User with ID 123 not found",
                        "code": "RESOURCE_NOT_FOUND",
                        "correlation_id": "123e4567-e89b-12d3-a456-426614174000",
                    },
                }
            },
        },
        "422": {
            "description": "Validation error",
            "content": {
                "application/json": {
                    "schema": {"$ref": "#/components/schemas/ValidationErrorResponse"},
                    "example": {
                        "detail": "Request validation error",
                        "errors": [
                            {
                                "field": "username",
                                "message": "This field is required.",
                                "error_type": "value_error.missing",
                            }
                        ],
                        "correlation_id": "123e4567-e89b-12d3-a456-426614174000",
                    },
                }
            },
        },
        "500": {
            "description": "Internal server error",
            "content": {
                "application/json": {
                    "schema": {"$ref": "#/components/schemas/ErrorResponse"},
                    "example": {
                        "detail": "Internal server error",
                        "code": "INTERNAL_SERVER_ERROR",
                        "correlation_id": "123e4567-e89b-12d3-a456-426614174000",
                    },
                }
            },
        },
    }

    components["responses"] = responses

    app.openapi_schema = openapi_schema
    return app.openapi_schema
