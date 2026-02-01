# app/features/task_logs/v1/workflow_routes.py
"""
Workflow management API endpoints for Celery Canvas workflows.
"""

from typing import List, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.core.context import get_correlation_id
from app.core.exceptions import ApplicationException
from app.dependencies.auth import get_current_active_user, get_current_tenant
from app.features.tenants.model import Tenant
from app.features.users.model import User
from app.utils.response import create_success_response

router = APIRouter()


# Request schemas
class ETLPipelineRequest(BaseModel):
    """Request to start an ETL pipeline workflow."""
    source: str = Field(..., min_length=1, max_length=200, description="Data source identifier")
    transformations: Optional[List[str]] = Field(
        default=None,
        description="List of transformations to apply"
    )
    destination: str = Field(default="database", description="Load destination")
    notify: bool = Field(default=True, description="Send completion notification")


class ParallelProcessingRequest(BaseModel):
    """Request to start parallel processing workflow."""
    items: List[dict] = Field(..., min_items=1, description="Items to process")
    batch_size: int = Field(default=10, ge=1, le=1000, description="Batch size")


class FanoutRequest(BaseModel):
    """Request to start fanout workflow."""
    data: dict = Field(..., description="Data to send to processors")
    processors: List[str] = Field(..., min_items=1, description="List of processor names")


class WorkflowStatusRequest(BaseModel):
    """Request to get workflow status."""
    task_id: str = Field(..., description="The workflow task ID")


class WorkflowRevokeRequest(BaseModel):
    """Request to revoke a workflow."""
    task_id: str = Field(..., description="The workflow task ID")
    terminate: bool = Field(default=False, description="Terminate running tasks")


# Endpoints
@router.post("/etl-pipeline", summary="Start ETL pipeline")
async def start_etl_pipeline(
    data: ETLPipelineRequest,
    current_user: User = Depends(get_current_active_user),
    tenant: Tenant = Depends(get_current_tenant),
):
    """
    Start an ETL (Extract-Transform-Load) pipeline workflow.

    The pipeline executes these steps sequentially:
    1. Extract data from the source
    2. Transform data with specified transformations
    3. Load data to the destination
    4. Send completion notification (optional)

    Returns the workflow task ID for tracking progress.
    """
    from app.tasks.workflows import execute_etl_pipeline

    task_id = execute_etl_pipeline(
        source=data.source,
        tenant_id=tenant.id,
        transformations=data.transformations,
        destination=data.destination,
        notify=data.notify,
    )

    return create_success_response(
        {
            "workflow_type": "etl_pipeline",
            "task_id": task_id,
            "source": data.source,
            "destination": data.destination,
            "tenant_id": tenant.id,
            "message": "ETL pipeline started",
        },
        request_id=get_correlation_id(),
    )


@router.post("/parallel-processing", summary="Start parallel processing")
async def start_parallel_processing(
    data: ParallelProcessingRequest,
    current_user: User = Depends(get_current_active_user),
    tenant: Tenant = Depends(get_current_tenant),
):
    """
    Start a parallel processing workflow.

    Items are split into batches and processed in parallel.
    Results are aggregated when all batches complete.

    Returns the workflow task ID for tracking progress.
    """
    from app.tasks.workflows import execute_parallel_processing

    task_id = execute_parallel_processing(
        items=data.items,
        tenant_id=tenant.id,
        batch_size=data.batch_size,
    )

    num_batches = (len(data.items) + data.batch_size - 1) // data.batch_size

    return create_success_response(
        {
            "workflow_type": "parallel_processing",
            "task_id": task_id,
            "total_items": len(data.items),
            "batch_size": data.batch_size,
            "num_batches": num_batches,
            "tenant_id": tenant.id,
            "message": "Parallel processing started",
        },
        request_id=get_correlation_id(),
    )


@router.post("/fanout", summary="Start fanout workflow")
async def start_fanout(
    data: FanoutRequest,
    current_user: User = Depends(get_current_active_user),
    tenant: Tenant = Depends(get_current_tenant),
):
    """
    Start a fanout workflow that sends data to multiple processors in parallel.

    Each processor receives the same data and processes it independently.

    Returns the task IDs for each processor.
    """
    from app.tasks.workflows import execute_fanout

    task_ids = execute_fanout(
        data=data.data,
        tenant_id=tenant.id,
        processors=data.processors,
    )

    return create_success_response(
        {
            "workflow_type": "fanout",
            "task_ids": task_ids,
            "processors": data.processors,
            "tenant_id": tenant.id,
            "message": "Fanout workflow started",
        },
        request_id=get_correlation_id(),
    )


@router.get("/status/{task_id}", summary="Get workflow status")
async def get_workflow_status(
    task_id: str,
    current_user: User = Depends(get_current_active_user),
):
    """
    Get the status of a workflow task.

    Returns the current state, whether it's complete, and the result if available.
    """
    from app.tasks.workflows import get_workflow_status as get_status

    status = get_status(task_id)

    return create_success_response(
        status,
        request_id=get_correlation_id(),
    )


@router.post("/revoke", summary="Revoke workflow")
async def revoke_workflow(
    data: WorkflowRevokeRequest,
    current_user: User = Depends(get_current_active_user),
):
    """
    Revoke/cancel a workflow task.

    If terminate=True, running tasks will be killed immediately.
    Otherwise, tasks will be marked for cancellation but may complete.

    Admin access recommended for termination.
    """
    from app.tasks.workflows import revoke_workflow as revoke

    result = revoke(data.task_id, terminate=data.terminate)

    return create_success_response(
        result,
        request_id=get_correlation_id(),
    )


@router.get("/types", summary="List workflow types")
async def list_workflow_types(
    current_user: User = Depends(get_current_active_user),
):
    """
    List available workflow types and their descriptions.
    """
    workflow_types = [
        {
            "type": "etl_pipeline",
            "name": "ETL Pipeline",
            "description": "Extract-Transform-Load pipeline for data processing",
            "endpoint": "/api/v1/workflows/etl-pipeline",
            "steps": ["extract_data", "transform_data", "load_data", "notify_completion"],
        },
        {
            "type": "parallel_processing",
            "name": "Parallel Processing",
            "description": "Process items in parallel batches with aggregation",
            "endpoint": "/api/v1/workflows/parallel-processing",
            "steps": ["process_batch (parallel)", "aggregate_results"],
        },
        {
            "type": "fanout",
            "name": "Fanout",
            "description": "Send data to multiple processors in parallel",
            "endpoint": "/api/v1/workflows/fanout",
            "steps": ["processor_1", "processor_2", "...", "processor_n"],
        },
    ]

    return create_success_response(
        {"workflow_types": workflow_types},
        request_id=get_correlation_id(),
    )
