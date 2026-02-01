#app/core/config.py
from typing import List, Optional

from pydantic import AnyUrl, Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from app.core.env_loader import load_environment
load_environment()


class BaseAppSettings(BaseSettings):
    # Metadata
    app_name: str = Field(default="User Authentication API", alias="APP_NAME")
    app_description: str = Field(
        default="This API is used for User Authentication", alias="APP_DESCRIPTION"
    )
    app_version: str = Field(default="1.0.0", alias="APP_VERSION")

    # Environment
    environment: str = Field(default="dev", alias="ENVIRONMENT")
    testing: bool = Field(default=False, alias="TESTING")
    debug: bool = Field(default=False, alias="DEBUG")

    # API
    api_prefix: str = Field(default="/api", alias="API_PREFIX")

    # Database
    database_url: AnyUrl = Field(
        default="postgres://postgres:postgres@db:5432/dev", alias="DATABASE_URL"
    )
    database_test_url: Optional[AnyUrl] = Field(
        default="postgres://postgres:postgres@db:5432/test", alias="DATABASE_TEST_URL"
    )

    # Security
    secret_key: str = Field(default="your-super-secret-key", alias="SECRET_KEY")
    algorithm: str = Field(default="HS256", alias="ALGORITHM")
    access_token_expire_minutes: int = Field(default=30, alias="ACCESS_TOKEN_EXPIRE_MINUTES")
    refresh_token_expire_minutes: int = Field(default=60 * 24 * 7, alias="REFRESH_TOKEN_EXPIRE_MINUTES")  # 7 days

    # CORS
    allowed_hosts: List[str] = Field(default=["*"], alias="ALLOWED_HOSTS")
    allow_credentials: bool = Field(default=True, alias="ALLOW_CREDENTIALS")

    # Rate Limiting
    rate_limit_requests: int = Field(default=100, alias="RATE_LIMIT_REQUESTS")
    rate_limit_window_seconds: int = Field(
        default=60, alias="RATE_LIMIT_WINDOW_SECONDS"
    )

    # Logging
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    log_format: str = Field(
        default="%(levelname)s: %(message)s: %(name)s: %(lineno)d - %(asctime)s",
        alias="LOG_FORMAT",
    )

    model_config = SettingsConfigDict(
        env_file_encoding="utf-8",
        case_sensitive=True
    )


class DevSettings(BaseAppSettings):
    """Development settings."""

    debug: bool = True
    testing: bool = False

    database_url: AnyUrl = Field(
        default="postgres://postgres:postgres@localhost:5432/dev", alias="DATABASE_URL"
    )

    log_level: str = Field(default="DEBUG", alias="LOG_LEVEL")

    rate_limit_requests: int = Field(default=1000, alias="RATE_LIMIT_REQUESTS")
    rate_limit_window_seconds: int = Field(
        default=60, alias="RATE_LIMIT_WINDOW_SECONDS"
    )


class TestSettings(BaseAppSettings):
    """Testing settings."""

    debug: bool = True
    testing: bool = True

    database_url: AnyUrl = Field(
        default="postgres://postgres:postgres@localhost:5432/test",
        alias="DATABASE_TEST_URL",
    )

    log_level: str = Field(default="WARNING", alias="LOG_LEVEL")

    rate_limit_requests: int = Field(
        default=10000, alias="RATE_LIMIT_REQUESTS"
    )  # Allow huge burst
    rate_limit_window_seconds: int = Field(
        default=60, alias="RATE_LIMIT_WINDOW_SECONDS"
    )


class ProdSettings(BaseAppSettings):
    """Production settings."""

    debug: bool = False
    testing: bool = False

    database_url: AnyUrl = Field(
        default="postgres://postgres:postgres@db:5432/prod", alias="DATABASE_URL"
    )

    allowed_hosts: List[str] = Field(
        default=["yourdomain.com"], alias="ALLOWED_HOSTS"  # Change for production!
    )

    log_level: str = Field(default="INFO", alias="LOG_LEVEL")

    rate_limit_requests: int = Field(default=100, alias="RATE_LIMIT_REQUESTS")
    rate_limit_window_seconds: int = Field(
        default=60, alias="RATE_LIMIT_WINDOW_SECONDS"
    )
