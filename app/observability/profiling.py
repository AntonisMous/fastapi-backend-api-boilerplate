# app/observability/profiling.py
"""
Performance profiling and slow query detection.

Provides:
- Request profiling middleware
- Slow query detection and logging
- Memory profiling
- CPU profiling endpoints
"""

import asyncio
import cProfile
import functools
import io
import logging
import pstats
import time
import traceback
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional

from fastapi import Request

logger = logging.getLogger(__name__)


@dataclass
class SlowQuery:
    """Represents a slow database query."""
    query: str
    duration_ms: float
    table: str
    operation: str
    timestamp: datetime
    traceback: Optional[str] = None
    parameters: Optional[Dict] = None


@dataclass
class RequestProfile:
    """Profile data for a single request."""
    request_id: str
    method: str
    path: str
    total_duration_ms: float
    db_time_ms: float
    db_queries: int
    slow_queries: List[SlowQuery]
    timestamp: datetime
    user_id: Optional[int] = None
    tenant_id: Optional[int] = None


class SlowQueryDetector:
    """
    Detects and logs slow database queries.

    Usage:
        detector = SlowQueryDetector(threshold_ms=100)

        with detector.track_query("SELECT * FROM users"):
            # Execute query
            pass
    """

    def __init__(
        self,
        threshold_ms: float = 100,
        max_queries: int = 1000,
        log_queries: bool = True,
    ):
        """
        Initialize the slow query detector.

        Args:
            threshold_ms: Queries slower than this are considered slow
            max_queries: Maximum slow queries to keep in memory
            log_queries: Whether to log slow queries
        """
        self.threshold_ms = threshold_ms
        self.max_queries = max_queries
        self.log_queries = log_queries
        self._slow_queries: List[SlowQuery] = []
        self._query_stats: Dict[str, Dict] = defaultdict(
            lambda: {"count": 0, "total_ms": 0, "max_ms": 0}
        )

    def record_query(
        self,
        query: str,
        duration_ms: float,
        table: str = "unknown",
        operation: str = "unknown",
        parameters: Optional[Dict] = None,
    ) -> Optional[SlowQuery]:
        """
        Record a query execution.

        Args:
            query: SQL query string
            duration_ms: Query duration in milliseconds
            table: Table name
            operation: Operation type (SELECT, INSERT, etc.)
            parameters: Query parameters

        Returns:
            SlowQuery if query was slow, None otherwise
        """
        # Update stats
        query_key = f"{operation}:{table}"
        stats = self._query_stats[query_key]
        stats["count"] += 1
        stats["total_ms"] += duration_ms
        stats["max_ms"] = max(stats["max_ms"], duration_ms)

        if duration_ms < self.threshold_ms:
            return None

        # Capture traceback for debugging
        tb = "".join(traceback.format_stack()[:-2])

        slow_query = SlowQuery(
            query=query[:1000],  # Truncate long queries
            duration_ms=duration_ms,
            table=table,
            operation=operation,
            timestamp=datetime.now(timezone.utc),
            traceback=tb,
            parameters=parameters,
        )

        # Store slow query
        self._slow_queries.append(slow_query)
        if len(self._slow_queries) > self.max_queries:
            self._slow_queries = self._slow_queries[-self.max_queries:]

        # Log slow query
        if self.log_queries:
            logger.warning(
                f"Slow query detected: {operation} on {table} "
                f"took {duration_ms:.2f}ms\n"
                f"Query: {query[:200]}..."
            )

        return slow_query

    def get_slow_queries(
        self,
        limit: int = 100,
        since: Optional[datetime] = None,
    ) -> List[SlowQuery]:
        """Get recent slow queries."""
        queries = self._slow_queries

        if since:
            queries = [q for q in queries if q.timestamp >= since]

        return queries[-limit:]

    def get_query_stats(self) -> Dict[str, Dict]:
        """Get query statistics by operation and table."""
        return dict(self._query_stats)

    def get_summary(self) -> Dict[str, Any]:
        """Get a summary of slow queries."""
        if not self._slow_queries:
            return {
                "total_slow_queries": 0,
                "threshold_ms": self.threshold_ms,
            }

        durations = [q.duration_ms for q in self._slow_queries]

        return {
            "total_slow_queries": len(self._slow_queries),
            "threshold_ms": self.threshold_ms,
            "avg_duration_ms": sum(durations) / len(durations),
            "max_duration_ms": max(durations),
            "by_table": self._group_by_field("table"),
            "by_operation": self._group_by_field("operation"),
        }

    def _group_by_field(self, field: str) -> Dict[str, int]:
        """Group slow queries by a field."""
        groups = defaultdict(int)
        for query in self._slow_queries:
            groups[getattr(query, field)] += 1
        return dict(groups)

    def clear(self) -> None:
        """Clear stored slow queries."""
        self._slow_queries.clear()


class RequestProfiler:
    """
    Profiles individual requests for performance analysis.

    Usage:
        profiler = RequestProfiler()

        async with profiler.profile_request(request):
            # Handle request
            pass
    """

    def __init__(
        self,
        slow_request_threshold_ms: float = 1000,
        max_profiles: int = 100,
    ):
        self.slow_request_threshold_ms = slow_request_threshold_ms
        self.max_profiles = max_profiles
        self._profiles: List[RequestProfile] = []
        self._current_profile: Optional[RequestProfile] = None

    class ProfileContext:
        """Context manager for request profiling."""

        def __init__(self, profiler: "RequestProfiler", request: Request):
            self.profiler = profiler
            self.request = request
            self.start_time = 0
            self.db_time_ms = 0
            self.db_queries = 0
            self.slow_queries: List[SlowQuery] = []

        async def __aenter__(self):
            self.start_time = time.perf_counter()
            self.profiler._current_profile = self
            return self

        async def __aexit__(self, exc_type, exc_val, exc_tb):
            duration_ms = (time.perf_counter() - self.start_time) * 1000

            # Get request context
            request_id = getattr(self.request.state, "correlation_id", "unknown")
            user_id = getattr(self.request.state, "user_id", None)
            tenant_id = getattr(self.request.state, "tenant_id", None)

            profile = RequestProfile(
                request_id=request_id,
                method=self.request.method,
                path=self.request.url.path,
                total_duration_ms=duration_ms,
                db_time_ms=self.db_time_ms,
                db_queries=self.db_queries,
                slow_queries=self.slow_queries,
                timestamp=datetime.now(timezone.utc),
                user_id=user_id,
                tenant_id=tenant_id,
            )

            self.profiler._store_profile(profile)
            self.profiler._current_profile = None

        def record_db_query(self, duration_ms: float, slow_query: Optional[SlowQuery] = None):
            """Record a database query within this request."""
            self.db_time_ms += duration_ms
            self.db_queries += 1
            if slow_query:
                self.slow_queries.append(slow_query)

    def profile_request(self, request: Request) -> ProfileContext:
        """Create a profiling context for a request."""
        return self.ProfileContext(self, request)

    def _store_profile(self, profile: RequestProfile) -> None:
        """Store a request profile."""
        # Only store slow requests
        if profile.total_duration_ms < self.slow_request_threshold_ms:
            return

        self._profiles.append(profile)
        if len(self._profiles) > self.max_profiles:
            self._profiles = self._profiles[-self.max_profiles:]

        logger.warning(
            f"Slow request: {profile.method} {profile.path} "
            f"took {profile.total_duration_ms:.2f}ms "
            f"({profile.db_queries} queries, {profile.db_time_ms:.2f}ms DB time)"
        )

    def get_current_profile(self) -> Optional[ProfileContext]:
        """Get the current request's profile context."""
        return self._current_profile

    def get_profiles(
        self,
        limit: int = 50,
        path_filter: Optional[str] = None,
    ) -> List[RequestProfile]:
        """Get stored request profiles."""
        profiles = self._profiles

        if path_filter:
            profiles = [p for p in profiles if path_filter in p.path]

        return profiles[-limit:]

    def get_summary(self) -> Dict[str, Any]:
        """Get profiling summary."""
        if not self._profiles:
            return {
                "total_profiles": 0,
                "threshold_ms": self.slow_request_threshold_ms,
            }

        durations = [p.total_duration_ms for p in self._profiles]
        db_times = [p.db_time_ms for p in self._profiles]

        return {
            "total_profiles": len(self._profiles),
            "threshold_ms": self.slow_request_threshold_ms,
            "avg_duration_ms": sum(durations) / len(durations),
            "max_duration_ms": max(durations),
            "avg_db_time_ms": sum(db_times) / len(db_times),
            "by_path": self._group_by_path(),
        }

    def _group_by_path(self) -> Dict[str, Dict]:
        """Group profiles by path."""
        groups = defaultdict(lambda: {"count": 0, "total_ms": 0})
        for profile in self._profiles:
            groups[profile.path]["count"] += 1
            groups[profile.path]["total_ms"] += profile.total_duration_ms
        return dict(groups)


class CPUProfiler:
    """
    CPU profiling for performance analysis.

    Usage:
        profiler = CPUProfiler()

        with profiler.profile():
            # Do work
            pass

        stats = profiler.get_stats()
    """

    def __init__(self):
        self._profiler: Optional[cProfile.Profile] = None
        self._stats: Optional[pstats.Stats] = None

    def start(self) -> None:
        """Start CPU profiling."""
        self._profiler = cProfile.Profile()
        self._profiler.enable()

    def stop(self) -> str:
        """Stop profiling and return stats."""
        if self._profiler:
            self._profiler.disable()

            stream = io.StringIO()
            self._stats = pstats.Stats(self._profiler, stream=stream)
            self._stats.sort_stats("cumulative")
            self._stats.print_stats(50)

            return stream.getvalue()
        return ""

    def profile(self):
        """Context manager for profiling."""
        return self

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.stop()

    def get_stats(self, sort_by: str = "cumulative", limit: int = 30) -> str:
        """Get profiling statistics."""
        if not self._stats:
            return "No profiling data available"

        stream = io.StringIO()
        stats = pstats.Stats(self._profiler, stream=stream)
        stats.sort_stats(sort_by)
        stats.print_stats(limit)

        return stream.getvalue()


class MemoryProfiler:
    """
    Memory profiling utilities.

    Tracks memory usage over time and detects leaks.
    """

    def __init__(self):
        self._snapshots: List[Dict[str, Any]] = []
        self._max_snapshots = 100

    def take_snapshot(self, label: str = "") -> Dict[str, Any]:
        """Take a memory snapshot."""
        try:
            import psutil
            import gc

            process = psutil.Process()
            memory_info = process.memory_info()

            snapshot = {
                "label": label,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "rss_mb": memory_info.rss / (1024 * 1024),
                "vms_mb": memory_info.vms / (1024 * 1024),
                "gc_objects": len(gc.get_objects()),
            }

            self._snapshots.append(snapshot)
            if len(self._snapshots) > self._max_snapshots:
                self._snapshots = self._snapshots[-self._max_snapshots:]

            return snapshot
        except Exception as e:
            return {"error": str(e)}

    def get_snapshots(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Get memory snapshots."""
        return self._snapshots[-limit:]

    def get_growth(self) -> Optional[Dict[str, float]]:
        """Calculate memory growth between first and last snapshot."""
        if len(self._snapshots) < 2:
            return None

        first = self._snapshots[0]
        last = self._snapshots[-1]

        return {
            "rss_growth_mb": last["rss_mb"] - first["rss_mb"],
            "vms_growth_mb": last["vms_mb"] - first["vms_mb"],
            "gc_objects_growth": last.get("gc_objects", 0) - first.get("gc_objects", 0),
        }

    def force_gc(self) -> Dict[str, Any]:
        """Force garbage collection and return stats."""
        import gc

        before = len(gc.get_objects())
        collected = gc.collect()
        after = len(gc.get_objects())

        return {
            "collected": collected,
            "objects_before": before,
            "objects_after": after,
            "objects_freed": before - after,
        }


# ============== Global Instances ==============

slow_query_detector = SlowQueryDetector(threshold_ms=100)
request_profiler = RequestProfiler(slow_request_threshold_ms=1000)
memory_profiler = MemoryProfiler()


# ============== Middleware ==============

class ProfilingMiddleware:
    """
    Middleware for automatic request profiling.

    Integrates with the request profiler to track all requests.
    """

    def __init__(
        self,
        app,
        profiler: Optional[RequestProfiler] = None,
        enabled: bool = True,
    ):
        self.app = app
        self.profiler = profiler or request_profiler
        self.enabled = enabled

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not self.enabled:
            return await self.app(scope, receive, send)

        request = Request(scope, receive, send)

        async with self.profiler.profile_request(request):
            return await self.app(scope, receive, send)


# ============== Decorators ==============

def profile_function(name: Optional[str] = None):
    """
    Decorator to profile a function's execution time.

    Usage:
        @profile_function()
        async def slow_function():
            pass
    """
    def decorator(func: Callable):
        func_name = name or f"{func.__module__}.{func.__name__}"

        @functools.wraps(func)
        async def async_wrapper(*args, **kwargs):
            start = time.perf_counter()
            try:
                return await func(*args, **kwargs)
            finally:
                duration_ms = (time.perf_counter() - start) * 1000
                if duration_ms > 100:  # Log slow functions
                    logger.debug(f"Function {func_name} took {duration_ms:.2f}ms")

        @functools.wraps(func)
        def sync_wrapper(*args, **kwargs):
            start = time.perf_counter()
            try:
                return func(*args, **kwargs)
            finally:
                duration_ms = (time.perf_counter() - start) * 1000
                if duration_ms > 100:
                    logger.debug(f"Function {func_name} took {duration_ms:.2f}ms")

        if asyncio.iscoroutinefunction(func):
            return async_wrapper
        return sync_wrapper

    return decorator
