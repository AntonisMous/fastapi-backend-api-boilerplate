#app/core/custom_logger.py
"""
Logging configuration for the application.

This module provides a customized logger with formatting and handlers already configured.
"""

import logging
import sys
from functools import lru_cache
from logging import Logger
from typing import Optional

from app.core.log_filter import CorrelationIdFilter
from app.core.settings_factory import get_settings

DEFAULT_LOG_FORMAT = (
    "%(asctime)s - %(levelname)s - %(name)s - %(correlation_id)s - %(message)s"
)


class CustomLogger:
    """Custom logger with pre-configured handlers and formatter."""

    def __init__(
        self, name: str, log_level: int = logging.INFO, log_format: Optional[str] = None
    ) -> None:
        """
        Initialize the CustomLogger.

        Args:
            name: The name of the logger (usually __name__)
            log_level: Logging level (e.g., logging.INFO)
            log_format: Custom log format (optional)
        """
        self.logger = logging.getLogger(name)
        self.logger.setLevel(log_level)

        # Avoid re-adding handlers in reloads
        if self.logger.hasHandlers():
            self.logger.handlers.clear()

        # Stream handler to stdout
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(log_level)

        # Formatter with correlation ID
        formatter = logging.Formatter(log_format or DEFAULT_LOG_FORMAT)
        console_handler.setFormatter(formatter)

        # Add correlation ID filter
        console_handler.addFilter(CorrelationIdFilter())

        # Add handler to logger
        self.logger.addHandler(console_handler)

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
    return CustomLogger(
        name=name,
        log_level=getattr(logging, settings.log_level.upper(), logging.INFO),
        log_format=settings.log_format,
    ).get_logger()
