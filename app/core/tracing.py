# app/core/tracing.py
"""
OpenTelemetry distributed tracing configuration.

Provides automatic tracing for:
- HTTP requests (FastAPI/Starlette)
- Database queries (Tortoise ORM)
- HTTP client calls (httpx, aiohttp)
- Celery tasks
- Redis operations

Traces are exported to an OTLP-compatible backend (Jaeger, Tempo, etc.)
"""

import functools
from contextlib import contextmanager
from typing import Any, Callable, Dict, Optional

from app.core.custom_logger import get_logger

logger = get_logger(__name__)

# Global tracer and provider references
_tracer = None
_tracer_provider = None
_initialized = False


def init_tracing() -> bool:
    """
    Initialize OpenTelemetry tracing.

    Returns True if tracing was initialized successfully, False otherwise.
    """
    global _tracer, _tracer_provider, _initialized

    if _initialized:
        return True

    try:
        from app.core.settings_factory import get_settings
        settings = get_settings()

        if not settings.otel_enabled:
            logger.info("OpenTelemetry tracing is disabled")
            return False

        from opentelemetry import trace
        from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.resources import Resource, SERVICE_NAME, SERVICE_VERSION
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
        from opentelemetry.sdk.trace.sampling import (
            ParentBasedTraceIdRatio,
            TraceIdRatioBased,
        )

        # Create resource with service information
        resource = Resource.create({
            SERVICE_NAME: settings.otel_service_name,
            SERVICE_VERSION: settings.app_version,
            "deployment.environment": settings.environment,
        })

        # Configure sampler
        sampler = ParentBasedTraceIdRatio(settings.otel_traces_sampler_arg)

        # Create tracer provider
        _tracer_provider = TracerProvider(
            resource=resource,
            sampler=sampler,
        )

        # Configure OTLP exporter
        headers = {}
        if settings.otel_exporter_otlp_headers:
            for header in settings.otel_exporter_otlp_headers.split(","):
                if "=" in header:
                    key, value = header.split("=", 1)
                    headers[key.strip()] = value.strip()

        otlp_exporter = OTLPSpanExporter(
            endpoint=settings.otel_exporter_otlp_endpoint,
            headers=headers or None,
        )

        # Add batch processor
        span_processor = BatchSpanProcessor(otlp_exporter)
        _tracer_provider.add_span_processor(span_processor)

        # Set as global tracer provider
        trace.set_tracer_provider(_tracer_provider)

        # Get tracer for this module
        _tracer = trace.get_tracer(
            settings.otel_service_name,
            settings.app_version,
        )

        _initialized = True
        logger.info(
            f"OpenTelemetry tracing initialized",
            extra={
                "service_name": settings.otel_service_name,
                "endpoint": settings.otel_exporter_otlp_endpoint,
                "sampler_ratio": settings.otel_traces_sampler_arg,
            },
        )

        return True

    except ImportError as e:
        logger.warning(
            f"OpenTelemetry packages not installed: {e}. "
            "Install with: pip install opentelemetry-api opentelemetry-sdk "
            "opentelemetry-exporter-otlp-proto-grpc"
        )
        return False

    except Exception as e:
        logger.error(f"Failed to initialize OpenTelemetry tracing: {e}")
        return False


def shutdown_tracing() -> None:
    """Shutdown the tracer provider and flush pending spans."""
    global _tracer_provider, _initialized

    if _tracer_provider:
        try:
            _tracer_provider.shutdown()
            logger.info("OpenTelemetry tracing shutdown")
        except Exception as e:
            logger.error(f"Error shutting down tracing: {e}")
        finally:
            _tracer_provider = None
            _initialized = False


def get_tracer(name: str = __name__):
    """
    Get a tracer instance.

    Args:
        name: The name for the tracer (usually __name__)

    Returns:
        A tracer instance, or a no-op tracer if tracing is not initialized
    """
    global _tracer

    if not _initialized:
        # Return a no-op tracer
        from opentelemetry import trace
        return trace.get_tracer(name)

    from opentelemetry import trace
    return trace.get_tracer(name)


def get_current_span():
    """Get the current active span."""
    from opentelemetry import trace
    return trace.get_current_span()


def get_current_trace_id() -> Optional[str]:
    """
    Get the current trace ID as a hex string.

    Returns None if no active span or tracing is disabled.
    """
    try:
        from opentelemetry import trace
        span = trace.get_current_span()
        if span and span.get_span_context().is_valid:
            return format(span.get_span_context().trace_id, "032x")
    except Exception:
        pass
    return None


def get_current_span_id() -> Optional[str]:
    """
    Get the current span ID as a hex string.

    Returns None if no active span or tracing is disabled.
    """
    try:
        from opentelemetry import trace
        span = trace.get_current_span()
        if span and span.get_span_context().is_valid:
            return format(span.get_span_context().span_id, "016x")
    except Exception:
        pass
    return None


@contextmanager
def create_span(
    name: str,
    attributes: Optional[Dict[str, Any]] = None,
    kind: str = "internal",
):
    """
    Context manager to create a new span.

    Args:
        name: Span name
        attributes: Optional span attributes
        kind: Span kind (internal, server, client, producer, consumer)

    Example:
        with create_span("process_order", {"order_id": 123}):
            process_order(123)
    """
    from opentelemetry import trace

    tracer = get_tracer(__name__)

    # Map kind string to SpanKind enum
    kind_map = {
        "internal": trace.SpanKind.INTERNAL,
        "server": trace.SpanKind.SERVER,
        "client": trace.SpanKind.CLIENT,
        "producer": trace.SpanKind.PRODUCER,
        "consumer": trace.SpanKind.CONSUMER,
    }
    span_kind = kind_map.get(kind.lower(), trace.SpanKind.INTERNAL)

    with tracer.start_as_current_span(name, kind=span_kind) as span:
        if attributes:
            for key, value in attributes.items():
                span.set_attribute(key, value)
        yield span


def traced(
    name: Optional[str] = None,
    attributes: Optional[Dict[str, Any]] = None,
    record_args: bool = False,
    record_result: bool = False,
):
    """
    Decorator to trace a function.

    Args:
        name: Custom span name (defaults to function name)
        attributes: Static attributes to add to span
        record_args: Whether to record function arguments as attributes
        record_result: Whether to record return value as attribute

    Example:
        @traced(record_args=True)
        def process_order(order_id: int, user_id: int):
            return {"status": "processed"}

        @traced(name="external.api.call")
        async def call_external_api():
            pass
    """
    def decorator(func: Callable) -> Callable:
        span_name = name or f"{func.__module__}.{func.__name__}"

        @functools.wraps(func)
        async def async_wrapper(*args, **kwargs):
            with create_span(span_name, attributes) as span:
                if record_args:
                    # Record positional args
                    for i, arg in enumerate(args):
                        if isinstance(arg, (str, int, float, bool)):
                            span.set_attribute(f"arg.{i}", arg)
                    # Record keyword args
                    for key, value in kwargs.items():
                        if isinstance(value, (str, int, float, bool)):
                            span.set_attribute(f"kwarg.{key}", value)

                try:
                    result = await func(*args, **kwargs)

                    if record_result and isinstance(result, (str, int, float, bool)):
                        span.set_attribute("result", result)

                    return result

                except Exception as e:
                    span.record_exception(e)
                    span.set_status(
                        status=trace.Status(trace.StatusCode.ERROR, str(e))
                    )
                    raise

        @functools.wraps(func)
        def sync_wrapper(*args, **kwargs):
            from opentelemetry import trace

            with create_span(span_name, attributes) as span:
                if record_args:
                    for i, arg in enumerate(args):
                        if isinstance(arg, (str, int, float, bool)):
                            span.set_attribute(f"arg.{i}", arg)
                    for key, value in kwargs.items():
                        if isinstance(value, (str, int, float, bool)):
                            span.set_attribute(f"kwarg.{key}", value)

                try:
                    result = func(*args, **kwargs)

                    if record_result and isinstance(result, (str, int, float, bool)):
                        span.set_attribute("result", result)

                    return result

                except Exception as e:
                    span.record_exception(e)
                    span.set_status(
                        status=trace.Status(trace.StatusCode.ERROR, str(e))
                    )
                    raise

        import asyncio
        if asyncio.iscoroutinefunction(func):
            return async_wrapper
        return sync_wrapper

    return decorator


def add_span_attributes(attributes: Dict[str, Any]) -> None:
    """
    Add attributes to the current span.

    Args:
        attributes: Dictionary of attributes to add
    """
    span = get_current_span()
    if span:
        for key, value in attributes.items():
            if isinstance(value, (str, int, float, bool)):
                span.set_attribute(key, value)


def record_exception(exception: Exception, attributes: Optional[Dict[str, Any]] = None) -> None:
    """
    Record an exception in the current span.

    Args:
        exception: The exception to record
        attributes: Additional attributes
    """
    from opentelemetry import trace

    span = get_current_span()
    if span:
        span.record_exception(exception, attributes=attributes)
        span.set_status(trace.Status(trace.StatusCode.ERROR, str(exception)))


def instrument_fastapi(app) -> None:
    """
    Instrument a FastAPI application for automatic tracing.

    Args:
        app: The FastAPI application instance
    """
    if not _initialized:
        return

    try:
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

        FastAPIInstrumentor.instrument_app(
            app,
            excluded_urls="health,healthz,readyz,livez,metrics",
        )
        logger.info("FastAPI instrumentation enabled")

    except ImportError:
        logger.warning(
            "opentelemetry-instrumentation-fastapi not installed. "
            "Install with: pip install opentelemetry-instrumentation-fastapi"
        )


def instrument_httpx() -> None:
    """Instrument httpx for outgoing HTTP request tracing."""
    if not _initialized:
        return

    try:
        from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentation

        HTTPXClientInstrumentation().instrument()
        logger.info("HTTPX instrumentation enabled")

    except ImportError:
        logger.debug("opentelemetry-instrumentation-httpx not installed")


def instrument_redis() -> None:
    """Instrument Redis for operation tracing."""
    if not _initialized:
        return

    try:
        from opentelemetry.instrumentation.redis import RedisInstrumentor

        RedisInstrumentor().instrument()
        logger.info("Redis instrumentation enabled")

    except ImportError:
        logger.debug("opentelemetry-instrumentation-redis not installed")


def instrument_celery() -> None:
    """Instrument Celery for task tracing."""
    if not _initialized:
        return

    try:
        from opentelemetry.instrumentation.celery import CeleryInstrumentor

        CeleryInstrumentor().instrument()
        logger.info("Celery instrumentation enabled")

    except ImportError:
        logger.debug("opentelemetry-instrumentation-celery not installed")


def instrument_all() -> None:
    """Enable all available instrumentations."""
    instrument_httpx()
    instrument_redis()
    instrument_celery()
