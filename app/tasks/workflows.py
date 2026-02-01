# app/tasks/workflows.py
"""
Celery Canvas workflows for complex task orchestration.

Canvas provides workflow primitives for building complex task pipelines:
- chain: Execute tasks sequentially, passing results between them
- group: Execute tasks in parallel
- chord: Execute tasks in parallel, then call a callback with all results
- chunks: Split large lists into smaller batches processed in parallel
"""

from datetime import datetime
from typing import Any, Dict, List, Optional
from uuid import uuid4

from celery import chain, chord, group, signature
from celery.canvas import Signature

from app.core.celery_app import celery_app
from app.core.custom_logger import get_logger
from app.tasks.base import logged_task, update_task_progress

logger = get_logger(__name__)


# ============================================================================
# Pipeline Tasks (for use in chains and chords)
# ============================================================================

@logged_task(
    celery_app,
    name="app.tasks.workflows.extract_data",
    max_retries=3,
)
async def extract_data(
    self,
    source: str,
    tenant_id: int,
    options: Optional[Dict] = None,
    **kwargs,
) -> Dict[str, Any]:
    """
    Extract data from a source (first step in ETL pipeline).

    Args:
        source: Data source identifier
        tenant_id: Tenant context
        options: Extraction options

    Returns:
        Extracted data with metadata
    """
    logger.info(f"Extracting data from {source} for tenant {tenant_id}")

    # Simulated extraction - replace with actual logic
    extracted_data = {
        "source": source,
        "tenant_id": tenant_id,
        "extracted_at": datetime.utcnow().isoformat(),
        "record_count": 100,  # Simulated
        "data": [
            {"id": i, "value": f"item_{i}"}
            for i in range(10)
        ],
    }

    return extracted_data


@logged_task(
    celery_app,
    name="app.tasks.workflows.transform_data",
    max_retries=3,
)
async def transform_data(
    self,
    extracted_result: Dict[str, Any],
    transformations: Optional[List[str]] = None,
    **kwargs,
) -> Dict[str, Any]:
    """
    Transform extracted data (second step in ETL pipeline).

    Args:
        extracted_result: Result from extract_data task
        transformations: List of transformation names to apply

    Returns:
        Transformed data
    """
    tenant_id = extracted_result.get("tenant_id")
    logger.info(f"Transforming data for tenant {tenant_id}")

    # Apply transformations - simulated
    transformed_data = extracted_result.get("data", [])
    transformations = transformations or ["uppercase", "validate"]

    for transform in transformations:
        if transform == "uppercase":
            transformed_data = [
                {**item, "value": item.get("value", "").upper()}
                for item in transformed_data
            ]
        elif transform == "validate":
            transformed_data = [
                {**item, "valid": True}
                for item in transformed_data
            ]

    return {
        **extracted_result,
        "transformed_at": datetime.utcnow().isoformat(),
        "transformations_applied": transformations,
        "data": transformed_data,
    }


@logged_task(
    celery_app,
    name="app.tasks.workflows.load_data",
    max_retries=3,
)
async def load_data(
    self,
    transformed_result: Dict[str, Any],
    destination: str = "database",
    **kwargs,
) -> Dict[str, Any]:
    """
    Load transformed data to destination (final step in ETL pipeline).

    Args:
        transformed_result: Result from transform_data task
        destination: Target destination

    Returns:
        Load results summary
    """
    tenant_id = transformed_result.get("tenant_id")
    data = transformed_result.get("data", [])
    logger.info(f"Loading {len(data)} records to {destination} for tenant {tenant_id}")

    # Simulated load - replace with actual logic
    return {
        "tenant_id": tenant_id,
        "destination": destination,
        "loaded_count": len(data),
        "loaded_at": datetime.utcnow().isoformat(),
        "source": transformed_result.get("source"),
        "pipeline_id": kwargs.get("pipeline_id", str(uuid4())),
    }


@logged_task(
    celery_app,
    name="app.tasks.workflows.process_batch",
    max_retries=3,
)
async def process_batch(
    self,
    batch_data: List[Dict],
    batch_id: int,
    tenant_id: int,
    **kwargs,
) -> Dict[str, Any]:
    """
    Process a batch of items (used in parallel workflows).

    Args:
        batch_data: List of items to process
        batch_id: Batch identifier
        tenant_id: Tenant context

    Returns:
        Batch processing results
    """
    logger.info(f"Processing batch {batch_id} with {len(batch_data)} items")

    processed = []
    for item in batch_data:
        # Simulated processing
        processed.append({
            **item,
            "processed": True,
            "batch_id": batch_id,
        })

    return {
        "batch_id": batch_id,
        "tenant_id": tenant_id,
        "processed_count": len(processed),
        "processed_at": datetime.utcnow().isoformat(),
        "items": processed,
    }


@logged_task(
    celery_app,
    name="app.tasks.workflows.aggregate_results",
    max_retries=3,
)
async def aggregate_results(
    self,
    results: List[Dict[str, Any]],
    tenant_id: Optional[int] = None,
    **kwargs,
) -> Dict[str, Any]:
    """
    Aggregate results from parallel tasks (chord callback).

    Args:
        results: List of results from parallel tasks
        tenant_id: Tenant context

    Returns:
        Aggregated summary
    """
    logger.info(f"Aggregating {len(results)} results")

    total_processed = sum(r.get("processed_count", 0) for r in results)
    batch_ids = [r.get("batch_id") for r in results]

    return {
        "tenant_id": tenant_id or results[0].get("tenant_id") if results else None,
        "total_batches": len(results),
        "total_processed": total_processed,
        "batch_ids": batch_ids,
        "aggregated_at": datetime.utcnow().isoformat(),
    }


@logged_task(
    celery_app,
    name="app.tasks.workflows.notify_completion",
    max_retries=3,
)
async def notify_completion(
    self,
    result: Dict[str, Any],
    notification_type: str = "email",
    **kwargs,
) -> Dict[str, Any]:
    """
    Send notification on workflow completion.

    Args:
        result: Previous task result
        notification_type: Type of notification

    Returns:
        Notification status
    """
    tenant_id = result.get("tenant_id")
    logger.info(f"Sending {notification_type} notification for tenant {tenant_id}")

    # Simulated notification - replace with actual logic
    return {
        "notification_sent": True,
        "notification_type": notification_type,
        "tenant_id": tenant_id,
        "notified_at": datetime.utcnow().isoformat(),
        "summary": result,
    }


# ============================================================================
# Workflow Builder Functions
# ============================================================================

def build_etl_pipeline(
    source: str,
    tenant_id: int,
    transformations: Optional[List[str]] = None,
    destination: str = "database",
    notify: bool = True,
) -> chain:
    """
    Build an ETL (Extract-Transform-Load) pipeline workflow.

    This creates a chain of tasks that execute sequentially:
    extract_data -> transform_data -> load_data -> notify_completion (optional)

    Args:
        source: Data source identifier
        tenant_id: Tenant context
        transformations: List of transformations to apply
        destination: Load destination
        notify: Whether to send completion notification

    Returns:
        Celery chain workflow

    Example:
        workflow = build_etl_pipeline("api_source", tenant_id=1)
        result = workflow.apply_async()
    """
    pipeline_id = str(uuid4())

    tasks = [
        extract_data.s(source=source, tenant_id=tenant_id, pipeline_id=pipeline_id),
        transform_data.s(transformations=transformations),
        load_data.s(destination=destination, pipeline_id=pipeline_id),
    ]

    if notify:
        tasks.append(notify_completion.s(notification_type="email"))

    return chain(*tasks)


def build_parallel_processing(
    items: List[Dict],
    tenant_id: int,
    batch_size: int = 10,
) -> chord:
    """
    Build a parallel processing workflow with aggregation.

    This creates a chord that:
    1. Splits items into batches
    2. Processes batches in parallel
    3. Aggregates all results in a callback

    Args:
        items: Items to process
        tenant_id: Tenant context
        batch_size: Number of items per batch

    Returns:
        Celery chord workflow

    Example:
        items = [{"id": i} for i in range(100)]
        workflow = build_parallel_processing(items, tenant_id=1, batch_size=10)
        result = workflow.apply_async()
    """
    # Split items into batches
    batches = [items[i:i + batch_size] for i in range(0, len(items), batch_size)]

    # Create parallel tasks for each batch
    parallel_tasks = group([
        process_batch.s(
            batch_data=batch,
            batch_id=idx,
            tenant_id=tenant_id,
        )
        for idx, batch in enumerate(batches)
    ])

    # Create chord with aggregation callback
    return chord(parallel_tasks, aggregate_results.s(tenant_id=tenant_id))


def build_fanout_workflow(
    data: Dict[str, Any],
    tenant_id: int,
    processors: List[str],
) -> group:
    """
    Build a fanout workflow that sends data to multiple processors in parallel.

    Args:
        data: Data to process
        tenant_id: Tenant context
        processors: List of processor names/types

    Returns:
        Celery group workflow

    Example:
        workflow = build_fanout_workflow(
            data={"event": "user_signup"},
            tenant_id=1,
            processors=["email", "sms", "webhook"]
        )
        result = workflow.apply_async()
    """
    tasks = []
    for processor in processors:
        tasks.append(
            process_batch.s(
                batch_data=[data],
                batch_id=hash(processor) % 1000,
                tenant_id=tenant_id,
                processor=processor,
            )
        )

    return group(*tasks)


def build_conditional_workflow(
    data: Dict[str, Any],
    tenant_id: int,
    condition_key: str = "type",
) -> Signature:
    """
    Build a workflow that routes to different tasks based on data conditions.

    This is useful for processing different types of events differently.

    Args:
        data: Data with condition field
        tenant_id: Tenant context
        condition_key: Key to check for routing

    Returns:
        Celery signature for the appropriate workflow

    Example:
        workflow = build_conditional_workflow(
            data={"type": "sync", "items": [...]},
            tenant_id=1,
        )
        result = workflow.apply_async()
    """
    condition = data.get(condition_key, "default")

    if condition == "etl":
        return build_etl_pipeline(
            source=data.get("source", "default"),
            tenant_id=tenant_id,
        )
    elif condition == "batch":
        return build_parallel_processing(
            items=data.get("items", []),
            tenant_id=tenant_id,
        )
    else:
        # Default: simple processing
        return process_batch.s(
            batch_data=[data],
            batch_id=0,
            tenant_id=tenant_id,
        )


# ============================================================================
# High-Level Workflow Execution Functions
# ============================================================================

def execute_etl_pipeline(
    source: str,
    tenant_id: int,
    transformations: Optional[List[str]] = None,
    destination: str = "database",
    notify: bool = True,
) -> str:
    """
    Execute an ETL pipeline and return the task ID.

    Args:
        source: Data source
        tenant_id: Tenant context
        transformations: Transformations to apply
        destination: Load destination
        notify: Send completion notification

    Returns:
        Task ID of the workflow

    Example:
        task_id = execute_etl_pipeline("api", tenant_id=1)
        # Track progress with task_id
    """
    workflow = build_etl_pipeline(
        source=source,
        tenant_id=tenant_id,
        transformations=transformations,
        destination=destination,
        notify=notify,
    )

    result = workflow.apply_async()
    logger.info(f"Started ETL pipeline, task_id={result.id}")
    return result.id


def execute_parallel_processing(
    items: List[Dict],
    tenant_id: int,
    batch_size: int = 10,
) -> str:
    """
    Execute parallel batch processing and return the task ID.

    Args:
        items: Items to process
        tenant_id: Tenant context
        batch_size: Batch size

    Returns:
        Task ID of the chord workflow

    Example:
        items = [{"id": i} for i in range(1000)]
        task_id = execute_parallel_processing(items, tenant_id=1, batch_size=50)
    """
    workflow = build_parallel_processing(
        items=items,
        tenant_id=tenant_id,
        batch_size=batch_size,
    )

    result = workflow.apply_async()
    logger.info(f"Started parallel processing, task_id={result.id}")
    return result.id


def execute_fanout(
    data: Dict[str, Any],
    tenant_id: int,
    processors: List[str],
) -> List[str]:
    """
    Execute fanout to multiple processors and return task IDs.

    Args:
        data: Data to send to processors
        tenant_id: Tenant context
        processors: List of processors

    Returns:
        List of task IDs (one per processor)

    Example:
        task_ids = execute_fanout(
            data={"event": "order_placed", "order_id": 123},
            tenant_id=1,
            processors=["inventory", "notification", "analytics"]
        )
    """
    workflow = build_fanout_workflow(
        data=data,
        tenant_id=tenant_id,
        processors=processors,
    )

    result = workflow.apply_async()
    task_ids = [r.id for r in result.results] if hasattr(result, 'results') else [result.id]
    logger.info(f"Started fanout to {len(processors)} processors")
    return task_ids


# ============================================================================
# Workflow Status Utilities
# ============================================================================

def get_workflow_status(task_id: str) -> Dict[str, Any]:
    """
    Get the status of a workflow task.

    Args:
        task_id: The task ID

    Returns:
        Status dictionary with state and result info
    """
    from celery.result import AsyncResult

    result = AsyncResult(task_id, app=celery_app)

    status = {
        "task_id": task_id,
        "state": result.state,
        "ready": result.ready(),
        "successful": result.successful() if result.ready() else None,
    }

    if result.ready():
        try:
            status["result"] = result.get(propagate=False)
        except Exception as e:
            status["error"] = str(e)

    if result.failed():
        status["error"] = str(result.result)
        status["traceback"] = result.traceback

    return status


def revoke_workflow(task_id: str, terminate: bool = False) -> Dict[str, Any]:
    """
    Revoke/cancel a workflow task.

    Args:
        task_id: The task ID to revoke
        terminate: Whether to terminate running tasks

    Returns:
        Revocation status
    """
    celery_app.control.revoke(task_id, terminate=terminate)

    return {
        "task_id": task_id,
        "revoked": True,
        "terminated": terminate,
    }
