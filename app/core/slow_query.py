# app/core/slow_query.py
"""
Slow query detection and logging for Tortoise ORM.

Monitors database query execution times and logs queries that
exceed configured thresholds. Useful for identifying performance
bottlenecks and optimizing database access patterns.
"""

import functools
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

from app.core.custom_logger import get_logger

logger = get_logger(__name__)


@dataclass
class SlowQueryConfig:
    """Configuration for slow query detection."""

    # Threshold in milliseconds for logging a warning
    warning_threshold_ms: int = 100

    # Threshold in milliseconds for logging an error
    error_threshold_ms: int = 500

    # Whether to log the query parameters
    log_params: bool = False

    # Whether to log stack traces
    log_stack_trace: bool = False

    # Maximum queries to keep in memory for analysis
    max_stored_queries: int = 1000


@dataclass
class QueryLog:
    """Record of a database query execution."""

    query: str
    duration_ms: float
    timestamp: datetime = field(default_factory=datetime.utcnow)
    params: Optional[Dict] = None
    stack_trace: Optional[str] = None
    connection_name: str = "default"


class SlowQueryMonitor:
    """
    Monitor for detecting and logging slow database queries.
    """

    def __init__(self, config: Optional[SlowQueryConfig] = None):
        self.config = config or SlowQueryConfig()
        self._queries: List[QueryLog] = []
        self._enabled = True

    def enable(self) -> None:
        """Enable slow query monitoring."""
        self._enabled = True

    def disable(self) -> None:
        """Disable slow query monitoring."""
        self._enabled = False

    def record_query(
        self,
        query: str,
        duration_ms: float,
        params: Optional[Dict] = None,
        connection_name: str = "default",
    ) -> None:
        """
        Record a query execution.

        Args:
            query: The SQL query string
            duration_ms: Execution time in milliseconds
            params: Query parameters
            connection_name: Database connection name
        """
        if not self._enabled:
            return

        # Create log entry
        log_entry = QueryLog(
            query=query,
            duration_ms=duration_ms,
            params=params if self.config.log_params else None,
            connection_name=connection_name,
        )

        # Add stack trace if configured
        if self.config.log_stack_trace and duration_ms >= self.config.warning_threshold_ms:
            import traceback
            log_entry.stack_trace = "".join(traceback.format_stack()[:-1])

        # Store query
        self._queries.append(log_entry)
        if len(self._queries) > self.config.max_stored_queries:
            self._queries.pop(0)

        # Log based on threshold
        if duration_ms >= self.config.error_threshold_ms:
            self._log_slow_query(log_entry, "error")
        elif duration_ms >= self.config.warning_threshold_ms:
            self._log_slow_query(log_entry, "warning")

    def _log_slow_query(self, log_entry: QueryLog, level: str) -> None:
        """Log a slow query."""
        log_data = {
            "event": "slow_query",
            "query": log_entry.query[:1000],  # Truncate very long queries
            "duration_ms": log_entry.duration_ms,
            "connection": log_entry.connection_name,
        }

        if log_entry.params:
            log_data["params"] = log_entry.params

        if log_entry.stack_trace:
            log_data["stack_trace"] = log_entry.stack_trace[:2000]

        message = f"Slow query detected ({log_entry.duration_ms:.2f}ms)"

        if level == "error":
            logger.error(message, extra=log_data)
        else:
            logger.warning(message, extra=log_data)

    def get_slow_queries(
        self,
        threshold_ms: Optional[float] = None,
        limit: int = 100,
    ) -> List[QueryLog]:
        """
        Get recorded slow queries.

        Args:
            threshold_ms: Minimum duration to include
            limit: Maximum number of queries to return

        Returns:
            List of slow query logs, sorted by duration descending
        """
        threshold = threshold_ms or self.config.warning_threshold_ms

        slow = [q for q in self._queries if q.duration_ms >= threshold]
        slow.sort(key=lambda q: q.duration_ms, reverse=True)

        return slow[:limit]

    def get_statistics(self) -> Dict[str, Any]:
        """Get query statistics."""
        if not self._queries:
            return {
                "total_queries": 0,
                "slow_queries": 0,
                "avg_duration_ms": 0,
                "max_duration_ms": 0,
            }

        durations = [q.duration_ms for q in self._queries]
        slow_count = sum(
            1 for d in durations
            if d >= self.config.warning_threshold_ms
        )

        return {
            "total_queries": len(self._queries),
            "slow_queries": slow_count,
            "avg_duration_ms": sum(durations) / len(durations),
            "max_duration_ms": max(durations),
            "min_duration_ms": min(durations),
            "warning_threshold_ms": self.config.warning_threshold_ms,
            "error_threshold_ms": self.config.error_threshold_ms,
        }

    def clear(self) -> None:
        """Clear recorded queries."""
        self._queries.clear()


# Global monitor instance
_monitor: Optional[SlowQueryMonitor] = None


def get_slow_query_monitor() -> SlowQueryMonitor:
    """Get or create the slow query monitor."""
    global _monitor

    if _monitor is None:
        _monitor = SlowQueryMonitor()

    return _monitor


@asynccontextmanager
async def track_query(query: str, params: Optional[Dict] = None):
    """
    Context manager to track query execution time.

    Usage:
        async with track_query("SELECT * FROM users WHERE id = ?", {"id": 1}):
            result = await execute_query(...)
    """
    monitor = get_slow_query_monitor()
    start_time = time.time()

    try:
        yield
    finally:
        duration_ms = (time.time() - start_time) * 1000
        monitor.record_query(query, duration_ms, params)


def track_query_sync(query: str, params: Optional[Dict] = None):
    """
    Decorator to track query execution time for sync functions.
    """
    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            monitor = get_slow_query_monitor()
            start_time = time.time()

            try:
                return func(*args, **kwargs)
            finally:
                duration_ms = (time.time() - start_time) * 1000
                monitor.record_query(query, duration_ms, params)

        return wrapper

    return decorator


def setup_tortoise_slow_query_logging(
    config: Optional[SlowQueryConfig] = None,
) -> None:
    """
    Setup slow query logging for Tortoise ORM.

    This patches Tortoise's connection execute methods to log slow queries.
    """
    global _monitor

    if config:
        _monitor = SlowQueryMonitor(config)
    else:
        _monitor = get_slow_query_monitor()

    try:
        from tortoise import Tortoise
        from tortoise.backends.base.client import BaseDBAsyncClient

        original_execute_query = BaseDBAsyncClient.execute_query

        async def patched_execute_query(self, query: str, values: list = None):
            start_time = time.time()

            try:
                return await original_execute_query(self, query, values)
            finally:
                duration_ms = (time.time() - start_time) * 1000
                _monitor.record_query(
                    query,
                    duration_ms,
                    {"values": values} if values else None,
                )

        BaseDBAsyncClient.execute_query = patched_execute_query
        logger.info("Tortoise ORM slow query logging enabled")

    except Exception as e:
        logger.warning(f"Failed to setup Tortoise slow query logging: {e}")


# API for retrieving slow query data
async def get_slow_query_report() -> Dict[str, Any]:
    """Get a report of slow queries for diagnostics."""
    monitor = get_slow_query_monitor()

    return {
        "statistics": monitor.get_statistics(),
        "slow_queries": [
            {
                "query": q.query[:500],
                "duration_ms": q.duration_ms,
                "timestamp": q.timestamp.isoformat(),
                "connection": q.connection_name,
            }
            for q in monitor.get_slow_queries(limit=20)
        ],
    }
