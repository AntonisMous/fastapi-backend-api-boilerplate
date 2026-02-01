# FastAPI Backend Service Boilerplate

A production-ready FastAPI backend service boilerplate with authentication, user management, background task processing, and best practices for scalable API development.

## Features

- **FastAPI Framework** - Modern, fast async Python web framework
- **JWT Authentication** - Secure token-based auth with access & refresh tokens
- **User Management** - Complete CRUD operations for users
- **Multi-Tenancy** - Built-in tenant isolation for SaaS applications
- **PostgreSQL + Tortoise ORM** - Async database with powerful ORM
- **Database Migrations** - Aerich migration system
- **Celery + Redis** - Background task processing with scheduling
- **Message Brokers** - Optional RabbitMQ and Kafka integration
- **Docker Ready** - Multi-stage builds with Docker Compose
- **Environment Management** - Separate configs for dev/test/prod
- **Rate Limiting** - Configurable request throttling
- **Correlation IDs** - Request tracing for debugging
- **Structured Logging** - Production-ready logging with context
- **API Versioning** - Built-in v1 prefix for future expansion
- **OpenAPI Docs** - Auto-generated Swagger UI & ReDoc
- **Comprehensive Health Checks** - Database, Redis, brokers, workers
- **WebSocket Task Updates** - Real-time task progress via WebSocket
- **Dead Letter Queue** - Failed task management and retry
- **Prometheus Metrics** - Production-ready metrics for monitoring

## Tech Stack

| Category | Technology |
|----------|------------|
| Framework | FastAPI 0.104.1 |
| ORM | Tortoise ORM 0.19.3 |
| Database | PostgreSQL + asyncpg |
| Migrations | Aerich 0.7.2 |
| Task Queue | Celery 5.3.4 + Redis |
| Message Brokers | RabbitMQ (aio-pika) + Kafka (aiokafka) |
| Auth | python-jose (JWT) + passlib + bcrypt |
| Validation | Pydantic 2.4.2 |
| Server | Uvicorn (dev) / Gunicorn (prod) |
| Monitoring | Prometheus (prometheus-client 0.19.0) |
| Real-time | WebSockets (websockets 12.0) |
| Testing | pytest 7.4.3 + httpx |

## Project Structure

```
├── app/
│   ├── api/
│   │   └── v1/                 # API version 1 routes
│   ├── core/
│   │   ├── config.py           # Settings management
│   │   ├── db.py               # Database configuration
│   │   ├── celery_app.py       # Celery configuration
│   │   ├── security.py         # JWT & password hashing
│   │   ├── exceptions.py       # Custom exceptions
│   │   ├── custom_logger.py    # Logging configuration
│   │   ├── metrics.py          # Prometheus metrics
│   │   ├── websocket_manager.py # WebSocket connection manager
│   │   └── task_broadcaster.py # Redis pub/sub for task updates
│   ├── features/
│   │   ├── auth/               # Authentication module
│   │   ├── users/              # User management module
│   │   ├── tenants/            # Multi-tenancy module
│   │   ├── items/              # Example CRUD module
│   │   ├── task_logs/          # Task logging & management
│   │   ├── health/             # Health check module
│   │   └── metrics/            # Prometheus metrics module
│   ├── messaging/              # Message broker abstraction
│   │   ├── base.py             # Publisher interface
│   │   ├── rabbitmq.py         # RabbitMQ implementation
│   │   ├── kafka.py            # Kafka implementation
│   │   ├── factory.py          # Publisher factory
│   │   └── manager.py          # Connection manager
│   ├── tasks/                  # Celery tasks
│   │   ├── base.py             # Base task with logging
│   │   ├── periodic.py         # Scheduled tasks
│   │   └── data_sync.py        # Data sync tasks
│   ├── middleware/             # Custom middleware
│   ├── dependencies/           # FastAPI dependencies
│   ├── utils/                  # Utility functions
│   └── main.py                 # Application entry point
├── compose/
│   ├── fastapi/                # FastAPI Docker config
│   ├── celery/                 # Celery Docker config
│   └── db/                     # PostgreSQL Docker config
├── migrations/                 # Database migrations
├── tests/                      # Test suite (143 tests)
├── .env.dev                    # Development environment
├── .env.test                   # Test environment
├── .env.prod                   # Production environment
├── docker-compose.yml          # Core services
├── docker-compose.brokers.yml  # Optional RabbitMQ + Kafka
├── Makefile                    # Development commands
└── requirements.txt            # Python dependencies
```

## Quick Start

### Prerequisites

- Docker and Docker Compose
- Python 3.10+ (for local development)
- Git

### Using Docker (Recommended)

1. **Clone the repository:**
   ```bash
   git clone https://github.com/yourusername/backend-service-boilerplate.git
   cd backend-service-boilerplate
   ```

2. **Start the services:**
   ```bash
   make docker-up
   ```

   This starts: API, PostgreSQL, Redis, Celery Worker, Celery Beat

3. **Initialize the database (first time only):**
   ```bash
   make docker-init-db
   ```

4. **Access the API:**
   - API: http://localhost:8000
   - Swagger UI: http://localhost:8000/docs
   - ReDoc: http://localhost:8000/redoc

### With Message Brokers (Optional)

To enable RabbitMQ and/or Kafka:

1. **Start with brokers:**
   ```bash
   make docker-up-brokers
   ```

2. **Enable in `.env.dev`:**
   ```bash
   RABBITMQ_ENABLED=True
   KAFKA_ENABLED=True
   ```

3. **Access broker UIs:**
   - RabbitMQ Management: http://localhost:15672 (guest/guest)
   - Kafka UI: http://localhost:8080

## API Endpoints

### Authentication (`/api/v1/auth`)

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/register` | Register a new user |
| POST | `/login` | Authenticate and get tokens |
| POST | `/refresh` | Refresh access token |

### Users (`/api/v1/users`)

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/me` | Get current user profile |
| GET | `/` | List all users (paginated) |
| PUT | `/{user_id}` | Update user |
| DELETE | `/{user_id}` | Deactivate user |

### Items (`/api/v1/items`)

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/` | Create a new item |
| GET | `/` | List items (paginated) |
| GET | `/{item_id}` | Get item by ID |
| PUT | `/{item_id}` | Update item |
| DELETE | `/{item_id}` | Delete item |

### Tasks (`/api/v1/tasks`)

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/` | List task logs (paginated, filterable) |
| GET | `/stats` | Get task execution statistics |
| GET | `/available` | List tasks available for triggering |
| GET | `/{task_id}` | Get task log details |
| GET | `/{task_id}/progress` | Get task progress |
| POST | `/trigger/{task_name}` | Trigger a task manually |
| POST | `/{task_id}/revoke` | Cancel a task |
| POST | `/revoke-all` | Bulk cancel pending tasks |

### Health (`/api/v1/health`)

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/` | Basic health check |
| GET | `/detailed` | Full service health (DB, Redis, brokers, workers) |
| GET | `/ready` | Kubernetes readiness probe |
| GET | `/live` | Kubernetes liveness probe |

### Dead Letter Queue (`/api/v1/dlq`)

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/` | List DLQ entries (paginated) |
| GET | `/stats` | Get DLQ statistics |
| GET | `/{entry_id}` | Get DLQ entry details |
| POST | `/{entry_id}/retry` | Retry a failed task |
| POST | `/{entry_id}/discard` | Discard a failed task |
| DELETE | `/{entry_id}` | Permanently delete entry |
| POST | `/bulk/retry` | Bulk retry failed tasks |
| POST | `/bulk/discard` | Bulk discard failed tasks |

### Metrics (`/api/v1/metrics`)

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/` | Prometheus metrics endpoint |

### WebSocket (`/api/v1/tasks`)

| Protocol | Endpoint | Description |
|----------|----------|-------------|
| WS | `/ws/tasks` | Real-time task updates |
| GET | `/ws/stats` | WebSocket connection stats |

## Background Tasks

### Celery Architecture

```
┌─────────────┐     ┌─────────────┐     ┌─────────────┐
│   FastAPI   │────▶│    Redis    │◀────│   Celery    │
│     API     │     │   (Broker)  │     │   Worker    │
└─────────────┘     └─────────────┘     └─────────────┘
                           │
                    ┌──────┴──────┐
                    │             │
              ┌─────▼─────┐ ┌─────▼─────┐
              │  Celery   │ │  Message  │
              │   Beat    │ │  Brokers  │
              │(Scheduler)│ │(RMQ/Kafka)│
              └───────────┘ └───────────┘
```

### Task Queues

| Queue | Priority | Use Case |
|-------|----------|----------|
| `high_priority` | Highest | Critical tasks, payments |
| `celery` | Normal | Default queue |
| `periodic` | Normal | Scheduled tasks |
| `bulk` | Low | Large batch operations |
| `dlq` | - | Dead letter queue for failed tasks |

### Built-in Tasks

| Task | Schedule | Description |
|------|----------|-------------|
| `cleanup_old_task_logs` | Hourly | Delete logs older than 30 days |
| `generate_task_report` | Daily | Generate task execution report |
| `sync_items_to_broker` | Manual | Sync items to message brokers |
| `process_and_stream` | Manual | Process data and stream events |

### Triggering Tasks

```bash
# Trigger immediately
curl -X POST http://localhost:8000/api/v1/tasks/trigger/sync_items_to_broker \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{"priority": "high"}'

# Schedule for later (eta)
curl -X POST http://localhost:8000/api/v1/tasks/trigger/cleanup_old_task_logs \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{"eta": "2024-12-01T00:00:00Z"}'

# Delay execution (countdown)
curl -X POST http://localhost:8000/api/v1/tasks/trigger/generate_task_report \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{"countdown": 3600}'
```

### Task Features

- **Automatic Logging** - All tasks logged to database with status tracking
- **Retry with Backoff** - Exponential backoff with jitter for transient failures
- **Progress Tracking** - Report progress for long-running tasks
- **Cancellation** - Revoke pending or running tasks
- **Priority Queues** - Route tasks by priority
- **Dead Letter Queue** - Failed tasks preserved for debugging

## Message Brokers

The application supports publishing events to RabbitMQ and/or Kafka simultaneously.

### Publishing Events

```python
from app.messaging import message_broker, Message

# Create a message
message = Message(
    topic="app.events.item.created",
    payload={"item_id": 1, "name": "New Item"},
    tenant_id=tenant.id,
)

# Publish to all enabled brokers
await message_broker.publish(message)
```

### Event Topics

| Topic | Description |
|-------|-------------|
| `app.events.item.created` | Item created |
| `app.events.item.synced` | Item synced to broker |
| `app.events.data.processed` | Data processing complete |
| `app.events.task.report` | Daily task report |

## WebSocket Task Updates

Real-time task progress updates via WebSocket connection.

### Connecting

```javascript
const ws = new WebSocket('ws://localhost:8000/api/v1/tasks/ws/tasks');

ws.onopen = () => {
  // Subscribe to a specific task
  ws.send(JSON.stringify({
    action: 'subscribe',
    task_id: 'abc-123-def'
  }));
};

ws.onmessage = (event) => {
  const data = JSON.parse(event.data);
  if (data.type === 'task_update') {
    console.log('Progress:', data.data.progress.percent + '%');
    console.log('Status:', data.data.status);
  }
};
```

### Message Types

| Type | Description |
|------|-------------|
| `connected` | Connection established |
| `subscribed` | Subscribed to task updates |
| `unsubscribed` | Unsubscribed from task |
| `task_update` | Task status/progress update |
| `error` | Error message |

## Dead Letter Queue

Failed tasks are automatically added to the DLQ for inspection and retry.

### Retrying a Failed Task

```bash
# View DLQ entries
curl http://localhost:8000/api/v1/dlq/ \
  -H "Authorization: Bearer <token>"

# Retry a specific entry
curl -X POST http://localhost:8000/api/v1/dlq/1/retry \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{"priority": "high"}'

# Bulk retry
curl -X POST http://localhost:8000/api/v1/dlq/bulk/retry \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{"entry_ids": [1, 2, 3]}'
```

## Prometheus Metrics

Production-ready metrics for monitoring with Prometheus.

### Accessing Metrics

```bash
curl http://localhost:8000/api/v1/metrics/
```

### Available Metrics

| Metric | Type | Description |
|--------|------|-------------|
| `http_requests_total` | Counter | Total HTTP requests |
| `http_request_duration_seconds` | Histogram | Request latency |
| `celery_task_executions_total` | Counter | Task executions by status |
| `celery_task_duration_seconds` | Histogram | Task duration |
| `celery_task_retries_total` | Counter | Task retry count |
| `celery_queue_depth` | Gauge | Tasks in each queue |
| `celery_active_workers` | Gauge | Active worker count |
| `dlq_entries_total` | Gauge | DLQ entries by status |
| `messages_published_total` | Counter | Messages published |
| `websocket_connections_active` | Gauge | Active WebSocket connections |

### Prometheus Configuration

```yaml
# prometheus.yml
scrape_configs:
  - job_name: 'fastapi'
    static_configs:
      - targets: ['localhost:8000']
    metrics_path: '/api/v1/metrics/'
```

## Configuration

### Environment Variables

| Variable | Description | Default |
|----------|-------------|---------|
| `APP_NAME` | Application name | FastAPI Backend Service |
| `ENVIRONMENT` | Environment (dev/test/prod) | dev |
| `DEBUG` | Enable debug mode | True |
| `DATABASE_URL` | PostgreSQL connection URL | - |
| `SECRET_KEY` | JWT signing key | **Change this!** |
| `CELERY_BROKER_URL` | Redis URL for Celery | redis://redis:6379/0 |
| `CELERY_TASK_ALWAYS_EAGER` | Run tasks synchronously | False |
| `RABBITMQ_ENABLED` | Enable RabbitMQ publishing | False |
| `KAFKA_ENABLED` | Enable Kafka publishing | False |
| `RABBITMQ_URL` | RabbitMQ connection URL | amqp://guest:guest@rabbitmq:5672/ |
| `KAFKA_BOOTSTRAP_SERVERS` | Kafka bootstrap servers | kafka:9092 |

## Development

### Available Make Commands

```bash
# Setup
make install          # Install dependencies
make dev-install      # Install with dev dependencies

# Development
make run-dev          # Run development server
make test             # Run tests (100 tests)
make format           # Format code (black + isort)
make lint             # Lint code (flake8)

# Celery
make celery-worker    # Start Celery worker locally
make celery-beat      # Start Celery Beat locally
make celery-flower    # Start Flower monitoring

# Database
make init-db          # Initialize database
make migrate          # Create migration
make upgrade-db       # Apply migrations

# Docker
make docker-up        # Start all services
make docker-down      # Stop all services
make docker-up-brokers   # Start with RabbitMQ + Kafka
make docker-down-brokers # Stop all including brokers
make docker-celery-logs  # View Celery logs
make docker-clean     # Remove everything
```

### Running Tests

```bash
# Run all tests (143 tests)
make test

# Run specific test file
docker-compose exec api python -m pytest tests/test_tasks.py -v

# Run with coverage
docker-compose exec api python -m pytest --cov=app tests/
```

### Adding a New Task

1. **Create the task in `app/tasks/`:**

```python
from app.core.celery_app import celery_app
from app.tasks.base import logged_task, update_task_progress

@logged_task(
    celery_app,
    name="app.tasks.my_module.my_task",
    max_retries=5,
    autoretry_for=(ConnectionError, TimeoutError),
)
async def my_task(self, tenant_id: int, items: list, **kwargs):
    total = len(items)
    for i, item in enumerate(items):
        # Process item
        process(item)

        # Report progress
        await update_task_progress(
            self.request.id,
            current=i + 1,
            total=total,
            message=f"Processing {item}"
        )

    return {"processed": total}
```

2. **Add to triggerable tasks in `app/features/task_logs/v1/routes.py`:**

```python
TRIGGERABLE_TASKS = {
    # ... existing tasks
    "my_task": "app.tasks.my_module.my_task",
}
```

## Architecture

### Design Patterns

- **Strategy Pattern** - Message broker implementations
- **Factory Pattern** - Publisher creation, settings factory
- **Composite Pattern** - Multi-broker publishing
- **Repository Pattern** - Data access abstraction
- **Decorator Pattern** - Task logging wrapper
- **Singleton Pattern** - Message broker manager

### Layered Architecture

```
┌─────────────────────────────────────┐
│           Routes Layer              │  ← HTTP endpoints
├─────────────────────────────────────┤
│          Service Layer              │  ← Business logic
├─────────────────────────────────────┤
│         Repository Layer            │  ← Data access
├─────────────────────────────────────┤
│           Model Layer               │  ← ORM models
└─────────────────────────────────────┘
         │
         ▼
┌─────────────────────────────────────┐
│         Background Tasks            │  ← Celery workers
├─────────────────────────────────────┤
│        Message Brokers              │  ← RabbitMQ / Kafka
└─────────────────────────────────────┘
```

## Docker Services

### Core Services (`docker-compose.yml`)

| Service | Port | Description |
|---------|------|-------------|
| api | 8000 | FastAPI application |
| db | 5432 | PostgreSQL database |
| redis | 6379 | Celery broker & cache |
| celery-worker | - | Task processor |
| celery-beat | - | Task scheduler |

### Optional Brokers (`docker-compose.brokers.yml`)

| Service | Port | Description |
|---------|------|-------------|
| rabbitmq | 5672, 15672 | AMQP broker + Management UI |
| zookeeper | 2181 | Kafka coordination |
| kafka | 9092 | Streaming platform |
| kafka-ui | 8080 | Kafka web interface |

## Troubleshooting

### Common Issues

**Celery worker not processing tasks:**
- Check Redis connection: `docker-compose logs redis`
- Check worker logs: `make docker-celery-logs`
- Verify queues: `docker-compose exec celery-worker celery -A app.core.celery_app inspect active_queues`

**Message broker connection failed:**
- Ensure broker is enabled in `.env`
- Check broker is running: `docker-compose ps`
- Verify connection URL in settings

**Database migration errors:**
- Ensure database is accessible
- Run: `docker-compose exec api aerich upgrade`

## Contributing

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/amazing-feature`)
3. Commit your changes (`git commit -m 'Add amazing feature'`)
4. Push to the branch (`git push origin feature/amazing-feature`)
5. Open a Pull Request

## License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.
