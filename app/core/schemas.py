# app/core/schemas.py
from typing import List, Optional

from pydantic import BaseModel, Field


class ErrorResponse(BaseModel):
    detail: str = Field(..., example="Resource not found.")
    code: Optional[str] = Field(None, example="RESOURCE_NOT_FOUND")
    correlation_id: str = Field(..., example="123e4567-e89b-12d3-a456-426614174000")


class ValidationErrorDetail(BaseModel):
    field: str = Field(..., example="username")
    message: str = Field(..., example="This field is required.")
    error_type: str = Field(..., example="value_error.missing")


class ValidationErrorResponse(BaseModel):
    detail: str = Field(..., example="Request validation error")
    errors: List[ValidationErrorDetail]
    correlation_id: str = Field(..., example="123e4567-e89b-12d3-a456-426614174000")
