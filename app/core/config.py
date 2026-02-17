#app/core/config.py
import secrets
from typing import List, Optional

from pydantic import AnyUrl, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from app.core.env_loader import load_environment
load_environment()

# Default secret key marker - used to detect if secret key was not set
_DEFAULT_SECRET_KEY = "CHANGE-ME-IN-PRODUCTION"


class BaseAppSettings(BaseSettings):
    # Metadata
    app_name: str = Field(default="FastAPI Backend Service", alias="APP_NAME")
    app_description: str = Field(
        default="A production-ready FastAPI backend service boilerplate", alias="APP_DESCRIPTION"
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
    secret_key: str = Field(default=_DEFAULT_SECRET_KEY, alias="SECRET_KEY")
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

    # Celery
    celery_broker_url: str = Field(default="redis://redis:6379/0", alias="CELERY_BROKER_URL")
    celery_result_backend: str = Field(default="redis://redis:6379/0", alias="CELERY_RESULT_BACKEND")
    celery_task_always_eager: bool = Field(default=False, alias="CELERY_TASK_ALWAYS_EAGER")
    celery_task_time_limit: int = Field(default=300, alias="CELERY_TASK_TIME_LIMIT")
    celery_worker_concurrency: int = Field(default=4, alias="CELERY_WORKER_CONCURRENCY")

    # Message Brokers (both can be enabled simultaneously)
    rabbitmq_enabled: bool = Field(default=False, alias="RABBITMQ_ENABLED")
    kafka_enabled: bool = Field(default=False, alias="KAFKA_ENABLED")

    # RabbitMQ
    rabbitmq_url: str = Field(default="amqp://guest:guest@rabbitmq:5672/", alias="RABBITMQ_URL")
    rabbitmq_exchange: str = Field(default="app_events", alias="RABBITMQ_EXCHANGE")

    # Kafka
    kafka_bootstrap_servers: str = Field(default="kafka:9092", alias="KAFKA_BOOTSTRAP_SERVERS")
    kafka_client_id: str = Field(default="fastapi-backend", alias="KAFKA_CLIENT_ID")

    # Default message topic
    default_message_topic: str = Field(default="app.events", alias="DEFAULT_MESSAGE_TOPIC")

    # Search
    search_engine: str = Field(default="meilisearch", alias="SEARCH_ENGINE")  # meilisearch, elasticsearch
    meilisearch_host: str = Field(default="http://localhost:7700", alias="MEILISEARCH_HOST")
    meilisearch_api_key: str = Field(default="", alias="MEILISEARCH_API_KEY")
    elasticsearch_hosts: str = Field(default="http://localhost:9200", alias="ELASTICSEARCH_HOSTS")
    elasticsearch_username: str = Field(default="", alias="ELASTICSEARCH_USERNAME")
    elasticsearch_password: str = Field(default="", alias="ELASTICSEARCH_PASSWORD")

    # Email
    email_provider: str = Field(default="console", alias="EMAIL_PROVIDER")  # console, smtp, sendgrid, ses
    email_from: str = Field(default="noreply@example.com", alias="EMAIL_FROM")
    smtp_host: str = Field(default="localhost", alias="SMTP_HOST")
    smtp_port: int = Field(default=587, alias="SMTP_PORT")
    smtp_username: str = Field(default="", alias="SMTP_USERNAME")
    smtp_password: str = Field(default="", alias="SMTP_PASSWORD")
    smtp_use_tls: bool = Field(default=True, alias="SMTP_USE_TLS")
    sendgrid_api_key: str = Field(default="", alias="SENDGRID_API_KEY")

    # File Storage
    storage_backend: str = Field(default="local", alias="STORAGE_BACKEND")  # local, s3, gcs
    storage_local_path: str = Field(default="./uploads", alias="STORAGE_LOCAL_PATH")
    s3_bucket: str = Field(default="", alias="S3_BUCKET")
    s3_region: str = Field(default="us-east-1", alias="S3_REGION")
    s3_endpoint_url: str = Field(default="", alias="S3_ENDPOINT_URL")  # For MinIO/localstack
    aws_access_key_id: str = Field(default="", alias="AWS_ACCESS_KEY_ID")
    aws_secret_access_key: str = Field(default="", alias="AWS_SECRET_ACCESS_KEY")
    gcs_bucket: str = Field(default="", alias="GCS_BUCKET")
    gcs_credentials_path: str = Field(default="", alias="GCS_CREDENTIALS_PATH")

    # Sentry Error Tracking
    sentry_dsn: str = Field(default="", alias="SENTRY_DSN")
    sentry_traces_sample_rate: float = Field(default=0.1, alias="SENTRY_TRACES_SAMPLE_RATE")
    sentry_profiles_sample_rate: float = Field(default=0.1, alias="SENTRY_PROFILES_SAMPLE_RATE")

    # OpenTelemetry / Distributed Tracing
    otel_enabled: bool = Field(default=False, alias="OTEL_ENABLED")
    otel_service_name: str = Field(default="fastapi-backend", alias="OTEL_SERVICE_NAME")
    otel_exporter_otlp_endpoint: str = Field(
        default="http://localhost:4317", alias="OTEL_EXPORTER_OTLP_ENDPOINT"
    )
    otel_exporter_otlp_headers: str = Field(default="", alias="OTEL_EXPORTER_OTLP_HEADERS")
    otel_traces_sampler: str = Field(default="parentbased_traceidratio", alias="OTEL_TRACES_SAMPLER")
    otel_traces_sampler_arg: float = Field(default=1.0, alias="OTEL_TRACES_SAMPLER_ARG")
    otel_log_correlation: bool = Field(default=True, alias="OTEL_LOG_CORRELATION")
    otel_console_export: bool = Field(default=False, alias="OTEL_CONSOLE_EXPORT")

    # Profiling & Performance
    profiling_enabled: bool = Field(default=True, alias="PROFILING_ENABLED")
    slow_query_threshold_ms: float = Field(default=100.0, alias="SLOW_QUERY_THRESHOLD_MS")
    slow_request_threshold_ms: float = Field(default=1000.0, alias="SLOW_REQUEST_THRESHOLD_MS")

    # OAuth2/Social Login
    # Google OAuth
    google_client_id: str = Field(default="", alias="GOOGLE_CLIENT_ID")
    google_client_secret: str = Field(default="", alias="GOOGLE_CLIENT_SECRET")
    google_redirect_uri: str = Field(
        default="http://localhost:8000/api/v1/oauth/callback/google",
        alias="GOOGLE_REDIRECT_URI"
    )

    # GitHub OAuth
    github_client_id: str = Field(default="", alias="GITHUB_CLIENT_ID")
    github_client_secret: str = Field(default="", alias="GITHUB_CLIENT_SECRET")
    github_redirect_uri: str = Field(
        default="http://localhost:8000/api/v1/oauth/callback/github",
        alias="GITHUB_REDIRECT_URI"
    )

    # Microsoft OAuth
    microsoft_client_id: str = Field(default="", alias="MICROSOFT_CLIENT_ID")
    microsoft_client_secret: str = Field(default="", alias="MICROSOFT_CLIENT_SECRET")
    microsoft_redirect_uri: str = Field(
        default="http://localhost:8000/api/v1/oauth/callback/microsoft",
        alias="MICROSOFT_REDIRECT_URI"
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

    # Celery runs tasks synchronously in tests
    celery_task_always_eager: bool = Field(default=True, alias="CELERY_TASK_ALWAYS_EAGER")

    # Disable message brokers in tests
    rabbitmq_enabled: bool = Field(default=False, alias="RABBITMQ_ENABLED")
    kafka_enabled: bool = Field(default=False, alias="KAFKA_ENABLED")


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

    @model_validator(mode="after")
    def validate_production_settings(self) -> "ProdSettings":
        """Validate critical settings for production environment."""
        # Ensure secret key is not the default
        if self.secret_key == _DEFAULT_SECRET_KEY:
            raise ValueError(
                "SECRET_KEY must be set to a secure value in production. "
                "Generate one with: openssl rand -hex 32"
            )

        # Ensure secret key has sufficient entropy (at least 32 characters)
        if len(self.secret_key) < 32:
            raise ValueError(
                "SECRET_KEY must be at least 32 characters long for production"
            )

        # Prevent wildcard CORS with credentials (security vulnerability)
        if "*" in self.allowed_hosts and self.allow_credentials:
            raise ValueError(
                "CORS misconfiguration: Cannot use wildcard '*' in ALLOWED_HOSTS "
                "when ALLOW_CREDENTIALS is True. This is a security vulnerability."
            )

        # Warn about placeholder domain
        if "yourdomain.com" in self.allowed_hosts:
            raise ValueError(
                "ALLOWED_HOSTS contains placeholder 'yourdomain.com'. "
                "Please set your actual domain(s)."
            )

        return self
