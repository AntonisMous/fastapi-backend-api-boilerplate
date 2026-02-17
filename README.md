# FastAPI Backend Service Boilerplate

A production-ready, enterprise-grade FastAPI backend service boilerplate with comprehensive authentication, security, observability, and compliance features for scalable SaaS applications.

## Features

### Core
- **FastAPI Framework** - Modern, fast async Python web framework
- **Multi-Tenancy** - Built-in tenant isolation for SaaS applications
- **PostgreSQL + Tortoise ORM** - Async database with powerful ORM
- **Database Migrations** - Aerich migration system
- **API Versioning** - Built-in v1 prefix for future expansion
- **OpenAPI Docs** - Auto-generated Swagger UI & ReDoc

### Authentication & Security
- **JWT Authentication** - Access & refresh tokens with configurable expiration
- **OAuth2/Social Login** - Google, GitHub, Microsoft integration
- **Two-Factor Authentication** - TOTP-based MFA with backup codes
- **Session Management** - Device tracking, concurrent session limits
- **Password Policies** - Complexity rules, breach detection (HaveIBeenPwned)
- **Brute Force Protection** - Progressive lockouts, IP & account-level
- **Suspicious Activity Detection** - New device/location, impossible travel detection
- **Request Signing** - HMAC-based request verification with replay protection
- **Security Headers** - CSP, HSTS, X-Frame-Options middleware
- **IP Filtering** - Allowlist/blocklist with CIDR support
- **API Key Authentication** - Scoped API keys with expiration

### Data & Storage
- **File Storage** - Local, S3, Google Cloud Storage backends
- **Field-level Encryption** - Fernet-based encryption for sensitive data
- **Soft Deletes** - Recoverable deletion with automatic purging
- **Full-text Search** - Meilisearch and Elasticsearch integration
- **Caching** - Redis-based with tag invalidation, stampede protection

### Background Processing
- **Celery + Redis** - Distributed task processing with scheduling
- **Message Brokers** - RabbitMQ and Kafka integration (simultaneous)
- **Workflows** - Multi-step task orchestration with DAG support
- **Dead Letter Queue** - Failed task management and retry
- **WebSocket Updates** - Real-time task progress

### Observability
- **Distributed Tracing** - OpenTelemetry with Jaeger/OTLP export
- **Prometheus Metrics** - HTTP, database, cache, business metrics
- **Deep Health Checks** - Database, Redis, brokers, disk, memory, CPU
- **Performance Profiling** - Slow query detection, request profiling
- **Structured Logging** - Correlation IDs, context propagation

### Compliance & Privacy (GDPR)
- **Consent Management** - Track user consent with audit trail
- **Data Export** - Right to access (download all user data)
- **Data Deletion** - Right to be forgotten (anonymization/deletion)
- **Data Retention** - Configurable policies with automated purging
- **Audit Logging** - Comprehensive action logging

### Enterprise Features
- **Feature Flags** - Tenant/user-level feature toggles
- **Webhooks** - Outbound event notifications with retry
- **Batch Operations** - Bulk create/update/delete with transactions
- **User Impersonation** - Admin access with full audit trail
- **Notifications** - In-app notifications with push token support
- **Rate Limiting** - Configurable request throttling

## Tech Stack

| Category | Technology |
|----------|------------|
| Framework | FastAPI 0.104.1 |
| ORM | Tortoise ORM 0.19.3 |
| Database | PostgreSQL + asyncpg |
| Cache | Redis 5.0.1 |
| Task Queue | Celery 5.3.4 |
| Message Brokers | RabbitMQ (aio-pika) + Kafka (aiokafka) |
| Auth | python-jose (JWT) + passlib + bcrypt |
| MFA | pyotp + qrcode |
| Tracing | OpenTelemetry 1.22.0 |
| Metrics | prometheus-client 0.19.0 |
| Search | Meilisearch + Elasticsearch |
| Storage | aioboto3 (S3) + google-cloud-storage |
| Encryption | cryptography (Fernet) |

## Project Structure

```
├── app/
│   ├── api/v1/                    # API version 1 routes
│   ├── core/
│   │   ├── config.py              # Settings management
│   │   ├── db.py                  # Database configuration
│   │   ├── celery_app.py          # Celery configuration
│   │   ├── security.py            # JWT & password hashing
│   │   ├── cache.py               # Redis caching utilities
│   │   ├── encryption.py          # Field-level encryption
│   │   ├── circuit_breaker.py     # Circuit breaker pattern
│   │   └── soft_delete.py         # Soft delete mixin
│   ├── features/
│   │   ├── auth/                  # JWT authentication
│   │   ├── users/                 # User management
│   │   ├── tenants/               # Multi-tenancy
│   │   ├── items/                 # Example CRUD module
│   │   ├── oauth/                 # Social login (Google, GitHub, Microsoft)
│   │   ├── mfa/                   # Two-factor authentication
│   │   ├── sessions/              # Session management
│   │   ├── password_policy/       # Password rules & breach detection
│   │   ├── security/              # Brute force, activity detection, signing
│   │   ├── api_keys/              # API key authentication
│   │   ├── audit/                 # Audit logging
│   │   ├── feature_flags/         # Feature toggles
│   │   ├── webhooks/              # Outbound webhooks
│   │   ├── files/                 # File upload/storage
│   │   ├── search/                # Full-text search
│   │   ├── notifications/         # In-app notifications
│   │   ├── impersonation/         # Admin impersonation
│   │   ├── batch/                 # Batch operations
│   │   ├── ip_filter/             # IP allowlist/blocklist
│   │   ├── privacy/               # GDPR compliance
│   │   ├── task_logs/             # Task logging & workflows
│   │   ├── health/                # Health checks
│   │   └── metrics/               # Prometheus metrics
│   ├── observability/             # Tracing, metrics, profiling
│   ├── messaging/                 # Message broker abstraction
│   ├── middleware/                # Security headers, etc.
│   ├── tasks/                     # Celery tasks
│   └── main.py                    # Application entry point
├── compose/                       # Docker configurations
├── migrations/                    # Database migrations
├── tests/                         # Test suite
└── docker-compose.yml             # Core services
```

## Quick Start

### Prerequisites

- Docker and Docker Compose
- Python 3.10+ (for local development)

### Using Docker (Recommended)

```bash
# Clone and start
git clone https://github.com/yourusername/backend-service-boilerplate.git
cd backend-service-boilerplate
make docker-up

# Initialize database (first time)
make docker-init-db

# Access the API
# API: http://localhost:8000
# Swagger UI: http://localhost:8000/docs
```

### With Message Brokers

```bash
# Start with RabbitMQ + Kafka
make docker-up-brokers

# Enable in .env.dev
RABBITMQ_ENABLED=True
KAFKA_ENABLED=True
```

## API Endpoints

### Authentication & Identity

| Prefix | Module | Description |
|--------|--------|-------------|
| `/api/v1/auth` | Auth | JWT login, register, refresh tokens |
| `/api/v1/oauth` | OAuth | Social login (Google, GitHub, Microsoft) |
| `/api/v1/mfa` | MFA | TOTP setup, verification, backup codes |
| `/api/v1/sessions` | Sessions | Active sessions, device management |
| `/api/v1/password` | Password | Password policies, change password |
| `/api/v1/users` | Users | User CRUD, profile management |

### Security

| Prefix | Module | Description |
|--------|--------|-------------|
| `/api/v1/security` | Security | Login history, alerts, lockout status |
| `/api/v1/api-keys` | API Keys | Create, list, revoke API keys |
| `/api/v1/ip-rules` | IP Filter | Manage IP allowlist/blocklist |
| `/api/v1/impersonate` | Impersonation | Admin user impersonation |

### Data & Content

| Prefix | Module | Description |
|--------|--------|-------------|
| `/api/v1/items` | Items | Example CRUD with tenant isolation |
| `/api/v1/files` | Files | Upload, download, manage files |
| `/api/v1/search` | Search | Full-text search across entities |
| `/api/v1/batch` | Batch | Bulk create/update/delete |

### Compliance & Privacy

| Prefix | Module | Description |
|--------|--------|-------------|
| `/api/v1/privacy/consents` | Consent | Manage user consent preferences |
| `/api/v1/privacy/export` | Export | Request data export (GDPR) |
| `/api/v1/privacy/deletion` | Deletion | Request data deletion (GDPR) |
| `/api/v1/privacy/retention` | Retention | Data retention policies (Admin) |
| `/api/v1/audit` | Audit | View audit logs |

### Platform

| Prefix | Module | Description |
|--------|--------|-------------|
| `/api/v1/feature-flags` | Flags | Feature flag management |
| `/api/v1/webhooks` | Webhooks | Webhook subscriptions |
| `/api/v1/notifications` | Notifications | In-app notifications |

### Operations

| Prefix | Module | Description |
|--------|--------|-------------|
| `/api/v1/tasks` | Tasks | Task logs, trigger, revoke |
| `/api/v1/workflows` | Workflows | Multi-step task workflows |
| `/api/v1/dlq` | DLQ | Dead letter queue management |
| `/api/v1/health` | Health | Basic health checks |
| `/api/v1/observability` | Observability | Deep health, metrics, profiling |

## Authentication

### JWT Authentication

```bash
# Register
curl -X POST http://localhost:8000/api/v1/auth/register \
  -H "Content-Type: application/json" \
  -d '{"email": "user@example.com", "password": "SecurePass123!", "username": "user"}'

# Login
curl -X POST http://localhost:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email": "user@example.com", "password": "SecurePass123!"}'
```

### OAuth2 Social Login

```bash
# Get authorization URL
curl http://localhost:8000/api/v1/oauth/authorize/google

# User is redirected to Google, then back to callback URL
# Callback exchanges code for tokens and creates/links account
```

Supported providers:
- Google (`/oauth/authorize/google`)
- GitHub (`/oauth/authorize/github`)
- Microsoft (`/oauth/authorize/microsoft`)

### Two-Factor Authentication

```bash
# Setup MFA (returns QR code)
curl -X POST http://localhost:8000/api/v1/mfa/setup \
  -H "Authorization: Bearer <token>"

# Verify and enable
curl -X POST http://localhost:8000/api/v1/mfa/verify \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{"code": "123456"}'

# Login with MFA
# Step 1: Normal login returns mfa_token
# Step 2: Verify MFA
curl -X POST http://localhost:8000/api/v1/mfa/verify-login \
  -H "Content-Type: application/json" \
  -d '{"mfa_token": "<token>", "code": "123456"}'
```

### API Key Authentication

```bash
# Create API key
curl -X POST http://localhost:8000/api/v1/api-keys \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{"name": "My API Key", "scopes": ["read", "write"]}'

# Use API key
curl http://localhost:8000/api/v1/items \
  -H "X-API-Key: <api_key>"
```

## Security Features

### Brute Force Protection

Automatic lockout after failed login attempts:
- 5 failures → 5 minute lockout
- 10 failures → 15 minute lockout
- 15 failures → 1 hour lockout
- 20 failures → 24 hour lockout

```bash
# Check lockout status
curl http://localhost:8000/api/v1/security/lockout-status \
  -H "Authorization: Bearer <token>"

# Admin: Unlock account
curl -X POST http://localhost:8000/api/v1/security/admin/unlock/user@example.com \
  -H "Authorization: Bearer <admin_token>"
```

### Suspicious Activity Detection

Automatically detects:
- New device fingerprints
- New geographic locations
- Impossible travel (login from different locations too quickly)
- Unusual login times
- Rapid repeated logins

```bash
# View login history
curl http://localhost:8000/api/v1/security/login-history \
  -H "Authorization: Bearer <token>"

# View security alerts
curl http://localhost:8000/api/v1/security/alerts \
  -H "Authorization: Bearer <token>"
```

### IP Filtering

```bash
# Add IP to allowlist
curl -X POST http://localhost:8000/api/v1/ip-rules \
  -H "Authorization: Bearer <admin_token>" \
  -H "Content-Type: application/json" \
  -d '{"ip_address": "192.168.1.0/24", "rule_type": "allow", "description": "Office network"}'
```

### Request Signing

For high-security endpoints, enable HMAC request signing:

```python
from app.features.security.request_signing import RequestSigner

signer = RequestSigner()
headers = signer.sign_request(
    secret_key="your-secret",
    method="POST",
    path="/api/v1/secure-endpoint",
    body=b'{"data": "value"}',
)
# Headers include: X-Signature, X-Timestamp, X-Nonce
```

## GDPR Compliance

### Consent Management

```bash
# Get all consents
curl http://localhost:8000/api/v1/privacy/consents \
  -H "Authorization: Bearer <token>"

# Update consent
curl -X POST http://localhost:8000/api/v1/privacy/consents \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{"consent_type": "marketing_email", "granted": true}'
```

### Data Export (Right to Access)

```bash
# Request export
curl -X POST http://localhost:8000/api/v1/privacy/export \
  -H "Authorization: Bearer <token>"

# Check status and download
curl http://localhost:8000/api/v1/privacy/export/1 \
  -H "Authorization: Bearer <token>"
```

### Data Deletion (Right to be Forgotten)

```bash
# Request deletion
curl -X POST http://localhost:8000/api/v1/privacy/deletion \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{"confirm": true, "reason": "No longer using service"}'
```

### Data Retention Policies

```bash
# Initialize default policies
curl -X POST http://localhost:8000/api/v1/privacy/retention/policies/initialize \
  -H "Authorization: Bearer <admin_token>"

# Execute retention policies manually
curl -X POST http://localhost:8000/api/v1/privacy/retention/execute \
  -H "Authorization: Bearer <admin_token>"
```

Default retention periods:
- Audit logs: 2 years
- Login history: 1 year
- Expired sessions: 30 days
- Read notifications: 90 days
- Consent audit logs: 7 years (legal requirement)

## Observability

### Distributed Tracing

Enable OpenTelemetry tracing:

```bash
# .env
OTEL_ENABLED=true
OTEL_SERVICE_NAME=fastapi-backend
OTEL_EXPORTER_OTLP_ENDPOINT=http://jaeger:4317
```

All requests automatically include trace context. View traces in Jaeger UI.

### Prometheus Metrics

```bash
# Scrape metrics
curl http://localhost:8000/api/v1/observability/prometheus
```

Available metrics:
- `http_requests_total` - Request count by method, endpoint, status
- `http_request_duration_seconds` - Request latency histogram
- `db_queries_total` - Database query count
- `db_query_duration_seconds` - Query latency histogram
- `db_slow_queries_total` - Slow query count
- `cache_hits_total` / `cache_misses_total` - Cache performance
- `user_signups_total` / `user_logins_total` - Business metrics
- `celery_tasks_total` - Task execution count
- `errors_total` - Error count by type

### Deep Health Checks

```bash
# Full health check
curl http://localhost:8000/api/v1/observability/health

# Kubernetes probes
curl http://localhost:8000/api/v1/observability/health/live
curl http://localhost:8000/api/v1/observability/health/ready
```

Checks: Database, Redis, RabbitMQ, Kafka, Disk, Memory, CPU

### Performance Profiling

```bash
# View slow queries (Admin)
curl http://localhost:8000/api/v1/observability/profiling/slow-queries \
  -H "Authorization: Bearer <admin_token>"

# View slow requests (Admin)
curl http://localhost:8000/api/v1/observability/profiling/requests \
  -H "Authorization: Bearer <admin_token>"

# Memory snapshots (Admin)
curl http://localhost:8000/api/v1/observability/profiling/memory \
  -H "Authorization: Bearer <admin_token>"
```

## Background Tasks

### Task Queues

| Queue | Priority | Use Case |
|-------|----------|----------|
| `high_priority` | Highest | Critical tasks |
| `celery` | Normal | Default queue |
| `periodic` | Normal | Scheduled tasks |
| `bulk` | Low | Batch operations |
| `dlq` | - | Failed tasks |

### Scheduled Tasks

| Task | Schedule | Description |
|------|----------|-------------|
| `cleanup_old_task_logs` | Hourly | Delete old task logs |
| `generate_task_report` | Daily | Task execution report |
| `execute_retention_policies` | Daily 2AM | GDPR data retention |
| `process_data_subject_requests` | Every 30min | Process GDPR requests |

### Workflows

Multi-step task orchestration:

```bash
# Create workflow
curl -X POST http://localhost:8000/api/v1/workflows \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "Data Pipeline",
    "steps": [
      {"task_name": "extract_data", "params": {}},
      {"task_name": "transform_data", "depends_on": ["extract_data"]},
      {"task_name": "load_data", "depends_on": ["transform_data"]}
    ]
  }'
```

## Configuration

### Environment Variables

#### Core
| Variable | Description | Default |
|----------|-------------|---------|
| `APP_NAME` | Application name | FastAPI Backend Service |
| `ENVIRONMENT` | dev/test/prod | dev |
| `SECRET_KEY` | JWT signing key | **Must change!** |
| `DATABASE_URL` | PostgreSQL URL | - |

#### Authentication
| Variable | Description | Default |
|----------|-------------|---------|
| `ACCESS_TOKEN_EXPIRE_MINUTES` | JWT access token TTL | 30 |
| `REFRESH_TOKEN_EXPIRE_MINUTES` | JWT refresh token TTL | 10080 |
| `GOOGLE_CLIENT_ID` | Google OAuth client ID | - |
| `GITHUB_CLIENT_ID` | GitHub OAuth client ID | - |
| `MICROSOFT_CLIENT_ID` | Microsoft OAuth client ID | - |

#### Message Brokers
| Variable | Description | Default |
|----------|-------------|---------|
| `CELERY_BROKER_URL` | Redis URL | redis://redis:6379/0 |
| `RABBITMQ_ENABLED` | Enable RabbitMQ | False |
| `KAFKA_ENABLED` | Enable Kafka | False |
| `RABBITMQ_URL` | RabbitMQ URL | amqp://guest:guest@rabbitmq:5672/ |
| `KAFKA_BOOTSTRAP_SERVERS` | Kafka servers | kafka:9092 |

#### Observability
| Variable | Description | Default |
|----------|-------------|---------|
| `OTEL_ENABLED` | Enable tracing | False |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | OTLP endpoint | http://localhost:4317 |
| `PROFILING_ENABLED` | Enable profiling | True |
| `SLOW_QUERY_THRESHOLD_MS` | Slow query threshold | 100 |

#### Storage
| Variable | Description | Default |
|----------|-------------|---------|
| `STORAGE_BACKEND` | local/s3/gcs | local |
| `S3_BUCKET` | S3 bucket name | - |
| `AWS_ACCESS_KEY_ID` | AWS access key | - |

## Docker Services

### Core Services

| Service | Port | Description |
|---------|------|-------------|
| api | 8000 | FastAPI application |
| db | 5432 | PostgreSQL database |
| redis | 6379 | Cache & Celery broker |
| celery-worker | - | Task processor |
| celery-beat | - | Task scheduler |

### Optional Services

| Service | Port | Description |
|---------|------|-------------|
| rabbitmq | 5672, 15672 | AMQP broker |
| kafka | 9092 | Streaming platform |
| jaeger | 16686 | Tracing UI |
| meilisearch | 7700 | Search engine |

## Development

### Make Commands

```bash
# Development
make run-dev              # Run development server
make test                 # Run tests
make format               # Format code
make lint                 # Lint code

# Database
make init-db              # Initialize database
make migrate              # Create migration
make upgrade-db           # Apply migrations

# Docker
make docker-up            # Start services
make docker-down          # Stop services
make docker-up-brokers    # Start with brokers
make docker-logs          # View logs
```

### Adding a New Feature Module

1. Create the module structure:
```
app/features/my_feature/
├── __init__.py
├── model.py           # Tortoise models
├── service.py         # Business logic
├── schemas.py         # Pydantic schemas
└── v1/
    ├── __init__.py
    └── routes.py      # API endpoints
```

2. Register the model in `app/core/db.py`
3. Register the router in `app/api/v1/__init__.py`
4. Create migration: `make migrate`

## Architecture

### Design Patterns

- **Strategy Pattern** - Message broker implementations, storage backends
- **Factory Pattern** - Publisher creation, settings factory
- **Repository Pattern** - Data access abstraction
- **Decorator Pattern** - Task logging, tracing, caching
- **Circuit Breaker** - External service resilience
- **Composite Pattern** - Multi-broker publishing

### Security Layers

```
┌─────────────────────────────────────────────┐
│              Rate Limiting                   │
├─────────────────────────────────────────────┤
│            Security Headers                  │
├─────────────────────────────────────────────┤
│             IP Filtering                     │
├─────────────────────────────────────────────┤
│      JWT / API Key Authentication            │
├─────────────────────────────────────────────┤
│         Brute Force Protection               │
├─────────────────────────────────────────────┤
│       Suspicious Activity Detection          │
├─────────────────────────────────────────────┤
│          Request Signing (optional)          │
└─────────────────────────────────────────────┘
```

## License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.
