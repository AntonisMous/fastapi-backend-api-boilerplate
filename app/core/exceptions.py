# app/core/exceptions.py
"""
Core exception definitions for the application.

This module contains all the custom exceptions used throughout the application.
"""

from fastapi import HTTPException


class ApplicationException(HTTPException):
    """Base exception for all application-specific exceptions."""

    def __init__(
        self, status_code: int, detail: str, headers: dict = None, code: str = None
    ):
        super().__init__(status_code=status_code, detail=detail, headers=headers)
        self.code = code


# API exceptions
class APIException(ApplicationException):
    """Base exception for API errors."""

    pass


class ResourceNotFoundException(APIException):
    """Exception raised when a resource is not found."""

    def __init__(self, resource_type: str, resource_id: str):
        super().__init__(
            status_code=404, detail=f"{resource_type} with ID {resource_id} not found"
        )


class ResourceCreateException(APIException):
    """Exception raised when a resource cannot be created."""

    def __init__(self, resource_type: str, detail: str = None):
        message = f"Failed to create {resource_type}"
        if detail:
            message = f"{message}: {detail}"
        super().__init__(status_code=400, detail=message)


class ResourceUpdateException(APIException):
    """Exception raised when a resource cannot be updated."""

    def __init__(self, resource_type: str, resource_id: str, detail: str = None):
        message = f"Failed to update {resource_type} with ID {resource_id}"
        if detail:
            message = f"{message}: {detail}"
        super().__init__(status_code=400, detail=message)


class ResourceDeleteException(APIException):
    """Exception raised when a resource cannot be deleted."""

    def __init__(self, resource_type: str, resource_id: str, detail: str = None):
        message = f"Failed to delete {resource_type} with ID {resource_id}"
        if detail:
            message = f"{message}: {detail}"
        super().__init__(status_code=400, detail=message)


# Database exceptions
class DatabaseException(ApplicationException):
    """Base exception for database errors."""

    pass


class DatabaseConnectionException(DatabaseException):
    """Exception raised when database connection fails."""

    def __init__(self):
        super().__init__(
            status_code=503, detail="Database connection error, please try again later"
        )


# Security exceptions
class SecurityException(ApplicationException):
    """Base exception for security-related errors."""

    pass


class RateLimitExceededException(SecurityException):
    """Exception raised when rate limit is exceeded."""

    def __init__(self, retry_after: int):
        super().__init__(
            status_code=429,
            detail=f"Rate limit exceeded. Try again in {retry_after} seconds.",
        )
        self.headers = {"Retry-After": str(retry_after)}
