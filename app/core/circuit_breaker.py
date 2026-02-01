# app/core/circuit_breaker.py
"""
Circuit Breaker pattern implementation for external service calls.

Prevents cascade failures by temporarily blocking calls to failing services
and allowing automatic recovery.

States:
- CLOSED: Normal operation, requests pass through
- OPEN: Service is failing, requests are blocked
- HALF_OPEN: Testing if service has recovered
"""

import asyncio
import functools
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from typing import Any, Callable, Dict, Optional, Set, Tuple, Type

from app.core.custom_logger import get_logger

logger = get_logger(__name__)


class CircuitState(str, Enum):
    """Circuit breaker states."""
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


@dataclass
class CircuitStats:
    """Statistics for a circuit breaker."""
    total_calls: int = 0
    successful_calls: int = 0
    failed_calls: int = 0
    rejected_calls: int = 0
    last_failure_time: Optional[float] = None
    last_success_time: Optional[float] = None
    consecutive_failures: int = 0
    consecutive_successes: int = 0


@dataclass
class CircuitBreakerConfig:
    """Configuration for a circuit breaker."""
    # Number of failures before opening circuit
    failure_threshold: int = 5
    # Time to wait before attempting recovery (seconds)
    recovery_timeout: int = 30
    # Number of successes needed to close circuit from half-open
    success_threshold: int = 3
    # Time window for counting failures (seconds)
    failure_window: int = 60
    # Exceptions that should trigger the circuit breaker
    expected_exceptions: Tuple[Type[Exception], ...] = (Exception,)
    # Exceptions that should NOT trigger the circuit breaker
    excluded_exceptions: Tuple[Type[Exception], ...] = ()
    # Fallback function to call when circuit is open
    fallback: Optional[Callable] = None
    # Callback when state changes
    on_state_change: Optional[Callable[[str, CircuitState, CircuitState], None]] = None


class CircuitBreaker:
    """
    Circuit Breaker implementation.

    Usage:
        breaker = CircuitBreaker("external-api")

        @breaker
        async def call_external_api():
            return await http_client.get("https://api.example.com/data")

        # Or use as context manager
        async with breaker:
            result = await http_client.get("https://api.example.com/data")
    """

    def __init__(
        self,
        name: str,
        config: Optional[CircuitBreakerConfig] = None,
    ):
        self.name = name
        self.config = config or CircuitBreakerConfig()
        self._state = CircuitState.CLOSED
        self._stats = CircuitStats()
        self._opened_at: Optional[float] = None
        self._failure_times: list = []
        self._lock = asyncio.Lock()

    @property
    def state(self) -> CircuitState:
        """Get current circuit state."""
        return self._state

    @property
    def stats(self) -> CircuitStats:
        """Get circuit statistics."""
        return self._stats

    @property
    def is_closed(self) -> bool:
        """Check if circuit is closed (normal operation)."""
        return self._state == CircuitState.CLOSED

    @property
    def is_open(self) -> bool:
        """Check if circuit is open (blocking calls)."""
        return self._state == CircuitState.OPEN

    @property
    def is_half_open(self) -> bool:
        """Check if circuit is half-open (testing recovery)."""
        return self._state == CircuitState.HALF_OPEN

    def _clean_old_failures(self) -> None:
        """Remove failures outside the failure window."""
        cutoff = time.time() - self.config.failure_window
        self._failure_times = [t for t in self._failure_times if t > cutoff]

    def _should_attempt_recovery(self) -> bool:
        """Check if enough time has passed to attempt recovery."""
        if self._opened_at is None:
            return False
        return time.time() - self._opened_at >= self.config.recovery_timeout

    async def _transition_to(self, new_state: CircuitState) -> None:
        """Transition to a new state."""
        old_state = self._state
        self._state = new_state

        if new_state == CircuitState.OPEN:
            self._opened_at = time.time()
            logger.warning(
                f"Circuit '{self.name}' OPENED after {self._stats.consecutive_failures} failures"
            )
        elif new_state == CircuitState.HALF_OPEN:
            logger.info(f"Circuit '{self.name}' entering HALF_OPEN state")
        elif new_state == CircuitState.CLOSED:
            self._opened_at = None
            self._stats.consecutive_failures = 0
            logger.info(f"Circuit '{self.name}' CLOSED - service recovered")

        # Call state change callback if configured
        if self.config.on_state_change:
            try:
                self.config.on_state_change(self.name, old_state, new_state)
            except Exception as e:
                logger.warning(f"State change callback failed: {e}")

    async def _record_success(self) -> None:
        """Record a successful call."""
        async with self._lock:
            self._stats.total_calls += 1
            self._stats.successful_calls += 1
            self._stats.consecutive_successes += 1
            self._stats.consecutive_failures = 0
            self._stats.last_success_time = time.time()

            if self._state == CircuitState.HALF_OPEN:
                if self._stats.consecutive_successes >= self.config.success_threshold:
                    await self._transition_to(CircuitState.CLOSED)

    async def _record_failure(self, exc: Exception) -> None:
        """Record a failed call."""
        async with self._lock:
            self._stats.total_calls += 1
            self._stats.failed_calls += 1
            self._stats.consecutive_failures += 1
            self._stats.consecutive_successes = 0
            self._stats.last_failure_time = time.time()
            self._failure_times.append(time.time())

            self._clean_old_failures()

            if self._state == CircuitState.HALF_OPEN:
                # Any failure in half-open state reopens the circuit
                await self._transition_to(CircuitState.OPEN)
            elif self._state == CircuitState.CLOSED:
                # Check if we should open the circuit
                if len(self._failure_times) >= self.config.failure_threshold:
                    await self._transition_to(CircuitState.OPEN)

    async def _can_execute(self) -> bool:
        """Check if a call can be executed."""
        async with self._lock:
            if self._state == CircuitState.CLOSED:
                return True

            if self._state == CircuitState.OPEN:
                if self._should_attempt_recovery():
                    await self._transition_to(CircuitState.HALF_OPEN)
                    return True
                self._stats.rejected_calls += 1
                return False

            # HALF_OPEN - allow the call
            return True

    def _is_expected_exception(self, exc: Exception) -> bool:
        """Check if exception should trigger circuit breaker."""
        if isinstance(exc, self.config.excluded_exceptions):
            return False
        return isinstance(exc, self.config.expected_exceptions)

    async def call(self, func: Callable, *args, **kwargs) -> Any:
        """
        Execute a function with circuit breaker protection.

        Args:
            func: Function to execute
            *args: Positional arguments
            **kwargs: Keyword arguments

        Returns:
            Function result

        Raises:
            CircuitOpenError: If circuit is open and no fallback
            Original exception: If call fails
        """
        if not await self._can_execute():
            # Try fallback if configured
            if self.config.fallback:
                logger.debug(f"Circuit '{self.name}' is OPEN, using fallback")
                if asyncio.iscoroutinefunction(self.config.fallback):
                    return await self.config.fallback(*args, **kwargs)
                return self.config.fallback(*args, **kwargs)

            raise CircuitOpenError(
                f"Circuit '{self.name}' is OPEN. "
                f"Retry after {self.config.recovery_timeout}s"
            )

        try:
            if asyncio.iscoroutinefunction(func):
                result = await func(*args, **kwargs)
            else:
                result = func(*args, **kwargs)

            await self._record_success()
            return result

        except Exception as e:
            if self._is_expected_exception(e):
                await self._record_failure(e)
            raise

    def __call__(self, func: Callable) -> Callable:
        """Use as decorator."""
        @functools.wraps(func)
        async def wrapper(*args, **kwargs):
            return await self.call(func, *args, **kwargs)
        return wrapper

    async def __aenter__(self):
        """Context manager entry."""
        if not await self._can_execute():
            raise CircuitOpenError(f"Circuit '{self.name}' is OPEN")
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit."""
        if exc_val is None:
            await self._record_success()
        elif self._is_expected_exception(exc_val):
            await self._record_failure(exc_val)
        return False  # Don't suppress exceptions

    def reset(self) -> None:
        """Reset the circuit breaker to closed state."""
        self._state = CircuitState.CLOSED
        self._stats = CircuitStats()
        self._opened_at = None
        self._failure_times = []
        logger.info(f"Circuit '{self.name}' manually reset")

    def get_status(self) -> Dict[str, Any]:
        """Get circuit breaker status."""
        return {
            "name": self.name,
            "state": self._state.value,
            "stats": {
                "total_calls": self._stats.total_calls,
                "successful_calls": self._stats.successful_calls,
                "failed_calls": self._stats.failed_calls,
                "rejected_calls": self._stats.rejected_calls,
                "consecutive_failures": self._stats.consecutive_failures,
                "consecutive_successes": self._stats.consecutive_successes,
            },
            "config": {
                "failure_threshold": self.config.failure_threshold,
                "recovery_timeout": self.config.recovery_timeout,
                "success_threshold": self.config.success_threshold,
            },
            "opened_at": datetime.fromtimestamp(self._opened_at).isoformat()
            if self._opened_at else None,
        }


class CircuitOpenError(Exception):
    """Raised when attempting to call through an open circuit."""
    pass


# Registry of circuit breakers
_circuit_breakers: Dict[str, CircuitBreaker] = {}


def get_circuit_breaker(
    name: str,
    config: Optional[CircuitBreakerConfig] = None,
) -> CircuitBreaker:
    """
    Get or create a circuit breaker by name.

    Circuit breakers are cached by name to maintain state across calls.

    Args:
        name: Unique name for the circuit breaker
        config: Configuration (only used on first creation)

    Returns:
        CircuitBreaker instance
    """
    if name not in _circuit_breakers:
        _circuit_breakers[name] = CircuitBreaker(name, config)
    return _circuit_breakers[name]


def circuit_breaker(
    name: str,
    failure_threshold: int = 5,
    recovery_timeout: int = 30,
    success_threshold: int = 3,
    expected_exceptions: Tuple[Type[Exception], ...] = (Exception,),
):
    """
    Decorator to apply circuit breaker to a function.

    Args:
        name: Circuit breaker name
        failure_threshold: Failures before opening
        recovery_timeout: Seconds before attempting recovery
        success_threshold: Successes needed to close
        expected_exceptions: Exceptions that trigger the breaker

    Example:
        @circuit_breaker("payment-api", failure_threshold=3)
        async def process_payment(amount: float):
            return await payment_api.charge(amount)
    """
    config = CircuitBreakerConfig(
        failure_threshold=failure_threshold,
        recovery_timeout=recovery_timeout,
        success_threshold=success_threshold,
        expected_exceptions=expected_exceptions,
    )

    breaker = get_circuit_breaker(name, config)

    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        async def wrapper(*args, **kwargs):
            return await breaker.call(func, *args, **kwargs)
        return wrapper

    return decorator


def get_all_circuit_statuses() -> Dict[str, Dict[str, Any]]:
    """Get status of all circuit breakers."""
    return {name: cb.get_status() for name, cb in _circuit_breakers.items()}


def reset_all_circuits() -> None:
    """Reset all circuit breakers."""
    for cb in _circuit_breakers.values():
        cb.reset()
