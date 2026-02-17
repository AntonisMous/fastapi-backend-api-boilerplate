# app/api/v1/__init__.py

"""
API V1 Router.

This module gathers all feature routes under API version 1.
"""

from fastapi import APIRouter

from app.features.auth.v1.routes import router as auth_router
from app.features.users.v1.routes import router as user_router
from app.features.health.v1.routes import router as health_router
from app.features.items.v1.routes import router as items_router
from app.features.task_logs.v1.routes import router as task_logs_router
from app.features.task_logs.v1.websocket import router as task_ws_router
from app.features.task_logs.v1.dlq_routes import router as dlq_router
from app.features.metrics.v1.routes import router as metrics_router
from app.features.audit.v1.routes import router as audit_router
from app.features.api_keys.v1.routes import router as api_keys_router
from app.features.feature_flags.v1.routes import router as feature_flags_router
from app.features.webhooks.v1.routes import router as webhooks_router
from app.features.task_logs.v1.workflow_routes import router as workflows_router
from app.features.files.v1.routes import router as files_router
from app.features.search.v1.routes import router as search_router
from app.features.oauth.v1.routes import router as oauth_router
from app.features.mfa.v1.routes import router as mfa_router
from app.features.sessions.v1.routes import router as sessions_router
from app.features.password_policy.v1.routes import router as password_policy_router
from app.features.ip_filter.v1.routes import router as ip_filter_router
from app.features.batch.v1.routes import router as batch_router
from app.features.notifications.v1.routes import router as notifications_router
from app.features.impersonation.v1.routes import router as impersonation_router
from app.features.security.v1.routes import router as security_router
from app.features.privacy.v1.routes import router as privacy_router
from app.observability.v1.routes import router as observability_router

api_v1_router = APIRouter()

# Include feature routers
api_v1_router.include_router(auth_router, prefix="/auth", tags=["Auth"])
api_v1_router.include_router(user_router, prefix="/users", tags=["Users"])
api_v1_router.include_router(health_router, prefix="/health", tags=["Health"])
api_v1_router.include_router(items_router, prefix="/items", tags=["Items"])
api_v1_router.include_router(task_logs_router, prefix="/tasks", tags=["Tasks"])
api_v1_router.include_router(task_ws_router, prefix="/tasks", tags=["Tasks WebSocket"])
api_v1_router.include_router(dlq_router, prefix="/dlq", tags=["Dead Letter Queue"])
api_v1_router.include_router(metrics_router, prefix="/metrics", tags=["Metrics"])
api_v1_router.include_router(audit_router, prefix="/audit", tags=["Audit"])
api_v1_router.include_router(api_keys_router, prefix="/api-keys", tags=["API Keys"])
api_v1_router.include_router(feature_flags_router, prefix="/feature-flags", tags=["Feature Flags"])
api_v1_router.include_router(webhooks_router, prefix="/webhooks", tags=["Webhooks"])
api_v1_router.include_router(workflows_router, prefix="/workflows", tags=["Workflows"])
api_v1_router.include_router(files_router, prefix="/files", tags=["Files"])
api_v1_router.include_router(search_router, prefix="/search", tags=["Search"])
api_v1_router.include_router(oauth_router, prefix="/oauth", tags=["OAuth"])
api_v1_router.include_router(mfa_router, prefix="/mfa", tags=["MFA"])
api_v1_router.include_router(sessions_router, prefix="/sessions", tags=["Sessions"])
api_v1_router.include_router(password_policy_router, prefix="/password", tags=["Password Policy"])
api_v1_router.include_router(ip_filter_router, prefix="/ip-rules", tags=["IP Filter"])
api_v1_router.include_router(batch_router, prefix="/batch", tags=["Batch Operations"])
api_v1_router.include_router(notifications_router, prefix="/notifications", tags=["Notifications"])
api_v1_router.include_router(impersonation_router, prefix="/impersonate", tags=["Impersonation"])
api_v1_router.include_router(security_router, prefix="/security", tags=["Security"])
api_v1_router.include_router(privacy_router, prefix="/privacy", tags=["Privacy"])
api_v1_router.include_router(observability_router, prefix="/observability", tags=["Observability"])
