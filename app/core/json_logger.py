# app/core/json_logger.py
"""
JSON logging formatter for structured logging in production.
"""

import json
import logging
import traceback
from datetime import datetime, timezone
from typing import Any


class JSONFormatter(logging.Formatter):
    """
    Custom JSON formatter for structured logging.

    Produces logs in a consistent JSON format suitable for log aggregation
    systems like ELK, Datadog, or CloudWatch.
    """

    def __init__(self, service_name: str = "fastapi-backend"):
        super().__init__()
        self.service_name = service_name

    def format(self, record: logging.LogRecord) -> str:
        """Format the log record as a JSON string."""
        log_data: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "service": self.service_name,
            "module": record.module,
            "function": record.funcName,
            "line": record.lineno,
        }

        # Add correlation ID if available
        correlation_id = getattr(record, "correlation_id", "N/A")
        log_data["correlation_id"] = correlation_id

        # Add exception info if present
        if record.exc_info:
            log_data["exception"] = {
                "type": record.exc_info[0].__name__ if record.exc_info[0] else None,
                "message": str(record.exc_info[1]) if record.exc_info[1] else None,
                "traceback": traceback.format_exception(*record.exc_info)
                if record.exc_info[0]
                else None,
            }

        # Add extra fields from the record
        extra_fields = {
            key: value
            for key, value in record.__dict__.items()
            if key
            not in {
                "name",
                "msg",
                "args",
                "created",
                "filename",
                "funcName",
                "levelname",
                "levelno",
                "lineno",
                "module",
                "msecs",
                "pathname",
                "process",
                "processName",
                "relativeCreated",
                "stack_info",
                "exc_info",
                "exc_text",
                "thread",
                "threadName",
                "message",
                "correlation_id",
                "taskName",
            }
        }
        if extra_fields:
            log_data["extra"] = extra_fields

        return json.dumps(log_data, default=str)


class DetailedFormatter(logging.Formatter):
    """
    Detailed text formatter for development/debugging.

    Produces human-readable logs with all relevant information.
    """

    FORMAT = (
        "%(asctime)s | %(levelname)-8s | %(correlation_id)s | "
        "%(name)s:%(funcName)s:%(lineno)d | %(message)s"
    )

    def __init__(self):
        super().__init__(fmt=self.FORMAT, datefmt="%Y-%m-%d %H:%M:%S")

    def format(self, record: logging.LogRecord) -> str:
        # Ensure correlation_id exists
        if not hasattr(record, "correlation_id"):
            record.correlation_id = "N/A"
        return super().format(record)
