# app/observability/tracing.py
"""
Distributed tracing with OpenTelemetry.

Provides request tracing across services with Jaeger/OTLP export.
"""

import logging
from contextlib import contextmanager
from functools import wraps
from typing import Any, Callable, Dict, Optional

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.instrumentation.redis import RedisInstrumentor
from opentelemetry.instrumentation.logging import LoggingInstrumentor
from opentelemetry.propagate import set_global_textmap
from opentelemetry.propagators.b3 import B3MultiFormat
from opentelemetry.sdk.resources import Resource, SERVICE_NAME, SERVICE_VERSION
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter
from opentelemetry.trace import Status, StatusCode, Span
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator

logger = logging.getLogger(__name__)

# Global tracer instance
_tracer: Optional[trace.Tracer] = None
_initialized = False


class TracingConfig:
    """Configuration for distributed tracing."""

    def __init__(
        self,
        service_name: str = "fastapi-backend",
        service_version: str = "1.0.0",
        environment: str = "development",
        otlp_endpoint: Optional[str] = None,
        jaeger_endpoint: Optional[str] = None,
        console_export: bool = False,
        sample_rate: float = 1.0,
        enabled: bool = True,
    ):
        self.service_name = service_name
        self.service_version = service_version
        self.environment = environment
        self.otlp_endpoint = otlp_endpoint
        self.jaeger_endpoint = jaeger_endpoint
        self.console_export = console_export
        self.sample_rate = sample_rate
        self.enabled = enabled


def init_tracing(
    app=None,
    config: Optional[TracingConfig] = None,
) -> Optional[trace.Tracer]:
    """
    Initialize distributed tracing.

    Args:
        app: FastAPI application instance
        config: Tracing configuration

    Returns:
        Configured tracer or None if disabled
    """
    global _tracer, _initialized

    if _initialized:
        return _tracer

    if config is None:
        from app.core.settings_factory import get_settings
        settings = get_settings()
        config = TracingConfig(
            service_name=getattr(settings, "otel_service_name", "fastapi-backend"),
            service_version=getattr(settings, "app_version", "1.0.0"),
            environment=getattr(settings, "environment", "development"),
            otlp_endpoint=getattr(settings, "otel_exporter_otlp_endpoint", None) if getattr(settings, "otel_enabled", False) else None,
            console_export=getattr(settings, "otel_console_export", False),
            enabled=getattr(settings, "otel_enabled", False),
        )

    if not config.enabled:
        logger.info("Distributed tracing is disabled")
        _initialized = True
        return None

    # Create resource with service information
    resource = Resource.create({
        SERVICE_NAME: config.service_name,
        SERVICE_VERSION: config.service_version,
        "deployment.environment": config.environment,
    })

    # Create tracer provider
    provider = TracerProvider(resource=resource)

    # Add exporters
    if config.otlp_endpoint:
        otlp_exporter = OTLPSpanExporter(
            endpoint=config.otlp_endpoint,
            insecure=True,
        )
        provider.add_span_processor(BatchSpanProcessor(otlp_exporter))
        logger.info(f"OTLP exporter configured: {config.otlp_endpoint}")

    if config.console_export:
        console_exporter = ConsoleSpanExporter()
        provider.add_span_processor(BatchSpanProcessor(console_exporter))
        logger.info("Console span exporter enabled")

    # Set global tracer provider
    trace.set_tracer_provider(provider)

    # Set up propagators for distributed context
    set_global_textmap(TraceContextTextMapPropagator())

    # Get tracer
    _tracer = trace.get_tracer(
        config.service_name,
        config.service_version,
    )

    # Instrument FastAPI
    if app:
        FastAPIInstrumentor.instrument_app(
            app,
            excluded_urls="health,metrics,ready,live",
        )
        logger.info("FastAPI instrumented for tracing")

    # Instrument HTTP client
    try:
        HTTPXClientInstrumentor().instrument()
        logger.info("HTTPX client instrumented for tracing")
    except Exception as e:
        logger.warning(f"Failed to instrument HTTPX: {e}")

    # Instrument Redis
    try:
        RedisInstrumentor().instrument()
        logger.info("Redis instrumented for tracing")
    except Exception as e:
        logger.warning(f"Failed to instrument Redis: {e}")

    # Instrument logging
    try:
        LoggingInstrumentor().instrument(set_logging_format=True)
        logger.info("Logging instrumented for tracing")
    except Exception as e:
        logger.warning(f"Failed to instrument logging: {e}")

    _initialized = True
    logger.info(f"Distributed tracing initialized for {config.service_name}")

    return _tracer


def get_tracer() -> Optional[trace.Tracer]:
    """Get the global tracer instance."""
    global _tracer
    return _tracer


@contextmanager
def trace_span(
    name: str,
    attributes: Optional[Dict[str, Any]] = None,
    kind: trace.SpanKind = trace.SpanKind.INTERNAL,
):
    """
    Context manager for creating a traced span.

    Args:
        name: Span name
        attributes: Optional span attributes
        kind: Span kind (INTERNAL, SERVER, CLIENT, PRODUCER, CONSUMER)

    Usage:
        with trace_span("process_order", {"order_id": 123}):
            # Do work
            pass
    """
    tracer = get_tracer()

    if tracer is None:
        yield None
        return

    with tracer.start_as_current_span(name, kind=kind) as span:
        if attributes:
            for key, value in attributes.items():
                span.set_attribute(key, value)
        try:
            yield span
        except Exception as e:
            span.set_status(Status(StatusCode.ERROR, str(e)))
            span.record_exception(e)
            raise


def trace_function(
    name: Optional[str] = None,
    attributes: Optional[Dict[str, Any]] = None,
):
    """
    Decorator for tracing a function.

    Args:
        name: Optional span name (defaults to function name)
        attributes: Optional static attributes

    Usage:
        @trace_function()
        async def process_order(order_id: int):
            pass

        @trace_function("custom.process", {"component": "orders"})
        def sync_function():
            pass
    """
    def decorator(func: Callable):
        span_name = name or f"{func.__module__}.{func.__name__}"

        @wraps(func)
        async def async_wrapper(*args, **kwargs):
            with trace_span(span_name, attributes) as span:
                if span:
                    # Add function arguments as attributes
                    for i, arg in enumerate(args[:3]):  # Limit to first 3 args
                        span.set_attribute(f"arg.{i}", str(arg)[:100])
                return await func(*args, **kwargs)

        @wraps(func)
        def sync_wrapper(*args, **kwargs):
            with trace_span(span_name, attributes) as span:
                if span:
                    for i, arg in enumerate(args[:3]):
                        span.set_attribute(f"arg.{i}", str(arg)[:100])
                return func(*args, **kwargs)

        if hasattr(func, "__await__") or str(func).startswith("<coroutine"):
            return async_wrapper

        import asyncio
        if asyncio.iscoroutinefunction(func):
            return async_wrapper

        return sync_wrapper

    return decorator


def add_span_attributes(attributes: Dict[str, Any]) -> None:
    """
    Add attributes to the current span.

    Args:
        attributes: Dict of attributes to add
    """
    span = trace.get_current_span()
    if span and span.is_recording():
        for key, value in attributes.items():
            span.set_attribute(key, value)


def add_span_event(
    name: str,
    attributes: Optional[Dict[str, Any]] = None,
) -> None:
    """
    Add an event to the current span.

    Args:
        name: Event name
        attributes: Optional event attributes
    """
    span = trace.get_current_span()
    if span and span.is_recording():
        span.add_event(name, attributes=attributes or {})


def set_span_error(
    error: Exception,
    message: Optional[str] = None,
) -> None:
    """
    Mark the current span as errored.

    Args:
        error: The exception that occurred
        message: Optional error message
    """
    span = trace.get_current_span()
    if span and span.is_recording():
        span.set_status(Status(StatusCode.ERROR, message or str(error)))
        span.record_exception(error)


def get_current_trace_id() -> Optional[str]:
    """Get the current trace ID as a hex string."""
    span = trace.get_current_span()
    if span:
        context = span.get_span_context()
        if context.is_valid:
            return format(context.trace_id, "032x")
    return None


def get_current_span_id() -> Optional[str]:
    """Get the current span ID as a hex string."""
    span = trace.get_current_span()
    if span:
        context = span.get_span_context()
        if context.is_valid:
            return format(context.span_id, "016x")
    return None


class TracingMiddleware:
    """
    Custom middleware for adding tracing context to requests.

    Use this for additional control beyond FastAPIInstrumentor.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        # Add custom attributes to the current span
        span = trace.get_current_span()
        if span and span.is_recording():
            # Add tenant context if available
            headers = dict(scope.get("headers", []))
            tenant_id = headers.get(b"x-tenant-id", b"").decode()
            if tenant_id:
                span.set_attribute("tenant.id", tenant_id)

            # Add user context if available (from auth middleware)
            user_id = scope.get("user_id")
            if user_id:
                span.set_attribute("user.id", user_id)

        return await self.app(scope, receive, send)
