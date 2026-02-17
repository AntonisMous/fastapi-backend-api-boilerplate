#app/core/db.py
"""
Database configuration and initialization.
"""

from tortoise import Tortoise
from app.core.settings_factory import get_settings
from app.core.custom_logger import get_logger

log = get_logger(__name__)
settings = get_settings()


def get_db_config():
    """
    Get the database configuration dictionary for Tortoise ORM.
    """
    return {
        "connections": {"default": str(settings.database_url)},
        "apps": {
            "models": {
                "models": [
                    "app.features.users.model",
                    "app.features.tenants.model",
                    "app.features.items.model",
                    "app.features.task_logs.model",
                    "app.features.task_logs.dlq_model",
                    "app.features.audit.model",
                    "app.features.api_keys.model",
                    "app.features.feature_flags.model",
                    "app.features.webhooks.model",
                    "app.features.files.model",
                    "app.features.email.model",
                    "app.features.oauth.model",
                    "app.features.mfa.model",
                    "app.features.sessions.model",
                    "app.features.password_policy.model",
                    "app.features.ip_filter.model",
                    "app.features.notifications.model",
                    "app.features.impersonation.model",
                    "app.features.security.activity_detection",
                    "app.features.privacy.model",
                    "aerich.models",  # Migrations models
                ],
                "default_connection": "default",
            },
        },
    }

TORTOISE_ORM = get_db_config()

async def init_db() -> None:
    log.info("Initializing database connection...")
    await Tortoise.init(config=get_db_config())
    log.info("Database initialized successfully.")

async def close_db() -> None:
    log.info("Closing database connection...")
    await Tortoise.close_connections()
    log.info("Database closed successfully.")

async def ping_db() -> None:
    """
    Ping the database to ensure the connection is alive.
    """
    try:
        await Tortoise.get_connection("default").execute_query("SELECT 1")
        log.info("Database ping successful.")
    except Exception as e:
        log.error(f"Database ping failed: {e}")
        raise RuntimeError("Database is not reachable.")

