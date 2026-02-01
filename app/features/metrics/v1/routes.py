# app/features/metrics/v1/routes.py
"""
Prometheus metrics endpoint.
"""

from fastapi import APIRouter, Response

from app.core.metrics import (
    get_metrics,
    get_metrics_content_type,
    update_queue_metrics,
    update_worker_metrics,
    update_dlq_metrics,
)
from app.core.websocket_manager import ws_manager
from app.core.metrics import update_websocket_connections

router = APIRouter()


@router.get("/", summary="Prometheus metrics")
async def metrics():
    """
    Prometheus metrics endpoint.

    Returns metrics in Prometheus text format for scraping by
    Prometheus server or compatible monitoring systems.

    Metrics include:
    - HTTP request counts and latency
    - Celery task execution counts and duration
    - Queue depth and worker counts
    - Dead Letter Queue statistics
    - WebSocket connection counts
    - Message broker publish counts
    """
    # Update dynamic metrics before generating output
    await update_queue_metrics()
    await update_worker_metrics()
    await update_dlq_metrics()
    update_websocket_connections(ws_manager.get_total_connections())

    # Generate metrics output
    metrics_output = get_metrics()

    return Response(
        content=metrics_output,
        media_type=get_metrics_content_type(),
    )
