# app/core/custom_logger.py
"""
Logging configuration for the application.

This module provides a customized logger with formatting and handlers already configured.
Supports both JSON (production) and detailed text (development) formats.
"""

import logging
import sys
from functools import lru_cache
from logging import Logger
from typing import Optional

from app.core.log_filter import CorrelationIdFilter
from app.core.json_logger import JSONFormatter, DetailedFormatter
from app.core.settings_factory import get_settings


class CustomLogger:
    """Custom logger with pre-configured handlers and formatter."""

    def __init__(
        self,
        name: str,
        log_level: int = logging.INFO,
        use_json: bool = False,
        service_name: str = "fastapi-backend",
    ) -> None:
        """
        Initialize the CustomLogger.

        Args:
            name: The name of the logger (usually __name__)
            log_level: Logging level (e.g., logging.INFO)
            use_json: Whether to use JSON format (for production)
            service_name: Service name to include in JSON logs
        """
        self.logger = logging.getLogger(name)
        self.logger.setLevel(log_level)

        # Avoid re-adding handlers in reloads
        if self.logger.hasHandlers():
            self.logger.handlers.clear()

        # Stream handler to stdout
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(log_level)

        # Choose formatter based on environment
        if use_json:
            formatter = JSONFormatter(service_name=service_name)
        else:
            formatter = DetailedFormatter()

        console_handler.setFormatter(formatter)

        # Add correlation ID filter
        console_handler.addFilter(CorrelationIdFilter())

        # Add handler to logger
        self.logger.addHandler(console_handler)

        # Prevent propagation to root logger
        self.logger.propagate = False

    def get_logger(self) -> Logger:
        """
        Return the configured logger instance.

        Returns:
            Logger: A logger instance with handlers and format set
        """
        return self.logger


@lru_cache()
def get_logger(name: str) -> Logger:
    """
    Cached helper to get a named logger using app settings.

    Args:
        name: The name of the logger (typically __name__)

    Returns:
        Logger: Configured and cached logger instance
    """
    settings = get_settings()

    # Use JSON logging in production, detailed text in dev/test
    use_json = settings.environment == "prod"

    return CustomLogger(
        name=name,
        log_level=getattr(logging, settings.log_level.upper(), logging.INFO),
        use_json=use_json,
        service_name=settings.app_name,
    ).get_logger()
