#app/core/context.py
from contextvars import ContextVar

# Declare the type explicitly: Optional[str]
correlation_id_var: ContextVar[str | None] = ContextVar("correlation_id", default=None)


def set_correlation_id(value: str):
    """Set the correlation ID for the current request context."""
    correlation_id_var.set(value)


def get_correlation_id() -> str | None:
    """Get the correlation ID for the current request context."""
    return correlation_id_var.get()
