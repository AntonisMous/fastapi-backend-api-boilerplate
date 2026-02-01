# app/utils/response.py
from datetime import datetime, timezone
from typing import Any, Dict, Generic, List, Optional, TypeVar

from pydantic import BaseModel, ConfigDict, Field

from app.utils.pagination import Page

T = TypeVar("T")
E = TypeVar("E")


class ErrorDetail(BaseModel):
    """
    Detailed error information.
    """

    field: str
    message: str
    error_type: str


class MetaData(BaseModel):
    """
    Metadata for API responses.
    """

    timestamp: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    pagination: Optional[Dict[str, Any]] = None
    request_id: Optional[str] = None


class ApiResponse(BaseModel, Generic[T, E]):
    """
    Standardized API response model.
    """

    success: bool
    data: Optional[T] = None
    error: Optional[str] = None
    errors: Optional[List[E]] = None
    meta: MetaData = Field(default_factory=MetaData)

    model_config = ConfigDict(from_attributes=True)


def create_success_response(
    data: Any = None, request_id: Optional[str] = None
) -> Dict[str, Any]:
    """
    Create a standardized success response.

    Args:
        data: Response data
        request_id: Optional request ID for tracing

    Returns:
        Dictionary with standardized response format
    """
    meta = MetaData(timestamp=datetime.now(timezone.utc).isoformat())
    if request_id:
        meta.request_id = request_id

    return ApiResponse(success=True, data=data, meta=meta).model_dump(exclude_none=True)


def create_error_response(
    message: str,
    errors: Optional[List[ErrorDetail]] = None,
    request_id: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Create a standardized error response.

    Args:
        message: Error message
        errors: Optional list of detailed errors
        request_id: Optional request ID for tracing

    Returns:
        Dictionary with standardized error response format
    """
    meta = MetaData(timestamp=datetime.now(timezone.utc).isoformat())
    if request_id:
        meta.request_id = request_id

    return ApiResponse(
        success=False, error=message, errors=errors, meta=meta
    ).model_dump(exclude_none=True)


def create_paginated_response(
    page: Page, request_id: Optional[str] = None
) -> Dict[str, Any]:
    """
    Create a standardized paginated response.

    Args:
        page: Page object with items and pagination metadata
        request_id: Optional request ID for tracing

    Returns:
        Dictionary with standardized paginated response format
    """
    meta = MetaData(
        timestamp=datetime.now(timezone.utc).isoformat(),
        pagination=page.meta.model_dump(),
    )
    if request_id:
        meta.request_id = request_id

    return ApiResponse(success=True, data=page.items, meta=meta).model_dump(
        exclude_none=True
    )
