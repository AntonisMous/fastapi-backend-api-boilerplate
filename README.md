# FastAPI Backend Service Boilerplate

A production-ready FastAPI backend service boilerplate with authentication, user management, and best practices for scalable API development.

## Features

- **FastAPI Framework** - Modern, fast async Python web framework
- **JWT Authentication** - Secure token-based auth with access & refresh tokens
- **User Management** - Complete CRUD operations for users
- **PostgreSQL + Tortoise ORM** - Async database with powerful ORM
- **Database Migrations** - Aerich migration system
- **Docker Ready** - Multi-stage builds with Docker Compose
- **Environment Management** - Separate configs for dev/test/prod
- **Rate Limiting** - Configurable request throttling
- **Correlation IDs** - Request tracing for debugging
- **Structured Logging** - Production-ready logging with context
- **API Versioning** - Built-in v1 prefix for future expansion
- **OpenAPI Docs** - Auto-generated Swagger UI & ReDoc

## Tech Stack

| Category | Technology |
|----------|------------|
| Framework | FastAPI 0.104.1 |
| ORM | Tortoise ORM 0.19.3 |
| Database | PostgreSQL + asyncpg |
| Migrations | Aerich 0.7.2 |
| Auth | python-jose (JWT) + passlib + bcrypt |
| Validation | Pydantic 2.4.2 |
| Server | Uvicorn (dev) / Gunicorn (prod) |
| Testing | pytest 7.4.3 + httpx |

## Project Structure

```
├── app/
│   ├── api/
│   │   └── v1/                 # API version 1 routes
│   ├── core/
│   │   ├── config.py           # Settings management
│   │   ├── db.py               # Database configuration
│   │   ├── security.py         # JWT & password hashing
│   │   ├── exceptions.py       # Custom exceptions
│   │   └── custom_logger.py    # Logging configuration
│   ├── features/
│   │   ├── auth/               # Authentication module
│   │   │   ├── schemas.py      # Request/response models
│   │   │   ├── service.py      # Business logic
│   │   │   └── v1/routes.py    # Auth endpoints
│   │   ├── users/              # User management module
│   │   │   ├── model.py        # User ORM model
│   │   │   ├── schemas.py      # Request/response models
│   │   │   ├── service.py      # Business logic
│   │   │   ├── repository.py   # Data access layer
│   │   │   └── v1/routes.py    # User endpoints
│   │   └── health/             # Health check module
│   ├── middleware/
│   │   ├── correlation.py      # Correlation ID middleware
│   │   ├── error_handlers.py   # Global exception handlers
│   │   └── rate_limiting.py    # Rate limiting middleware
│   ├── dependencies/           # FastAPI dependencies
│   ├── utils/                  # Utility functions
│   └── main.py                 # Application entry point
├── compose/
│   ├── fastapi/                # FastAPI Docker config
│   └── db/                     # PostgreSQL Docker config
├── migrations/                 # Database migrations
├── tests/                      # Test suite
├── .env.dev                    # Development environment
├── .env.test                   # Test environment
├── .env.prod                   # Production environment
├── docker-compose.yml          # Docker orchestration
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

2. **Create environment file:**
   ```bash
   cp .env.example .env.prod
   # Edit .env.prod with your configuration
   ```

3. **Start the services:**
   ```bash
   docker-compose up -d
   ```

4. **Access the API:**
   - API: http://localhost:8000
   - Swagger UI: http://localhost:8000/docs
   - ReDoc: http://localhost:8000/redoc

### Local Development

1. **Create virtual environment:**
   ```bash
   python -m venv .venv
   source .venv/bin/activate  # Linux/Mac
   # or
   .venv\Scripts\activate     # Windows
   ```

2. **Install dependencies:**
   ```bash
   make install
   # or
   pip install -r requirements.txt
   ```

3. **Set up environment:**
   ```bash
   cp .env.example .env.dev
   # Edit .env.dev - update DATABASE_URL to point to your PostgreSQL instance
   ```

4. **Start PostgreSQL** (if not using Docker):
   ```bash
   # Using Docker for just the database
   docker-compose up -d db
   ```

5. **Initialize database:**
   ```bash
   make init-db
   ```

6. **Run the development server:**
   ```bash
   make run-dev
   # or
   uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
   ```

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

### Health (`/api/v1/health`)

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/` | Health check |

## Configuration

### Environment Variables

| Variable | Description | Default |
|----------|-------------|---------|
| `APP_NAME` | Application name | FastAPI Backend Service |
| `ENVIRONMENT` | Environment (dev/test/prod) | dev |
| `DEBUG` | Enable debug mode | True |
| `DATABASE_URL` | PostgreSQL connection URL | - |
| `SECRET_KEY` | JWT signing key | **Change this!** |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Access token TTL | 30 |
| `REFRESH_TOKEN_EXPIRE_MINUTES` | Refresh token TTL | 10080 (7 days) |
| `ALLOWED_HOSTS` | CORS allowed origins | ["*"] |
| `RATE_LIMIT_REQUESTS` | Requests per window | 100 |
| `RATE_LIMIT_WINDOW_SECONDS` | Rate limit window | 60 |
| `LOG_LEVEL` | Logging level | INFO |

### Security Notes

Before deploying to production:

1. **Generate a secure SECRET_KEY:**
   ```bash
   openssl rand -hex 32
   ```

2. **Update ALLOWED_HOSTS** with your domain(s)

3. **Use strong database credentials**

4. **Enable HTTPS** in your reverse proxy

## Development

### Available Make Commands

```bash
make install          # Install dependencies
make dev-install      # Install with dev dependencies
make run-dev          # Run development server
make run-test         # Run with test config
make run-prod         # Run with prod config
make test             # Run tests
make format           # Format code (black + isort)
make lint             # Lint code (flake8)
make init-db          # Initialize database
make migrate          # Create migration
make upgrade-db       # Apply migrations
make downgrade-db     # Rollback migration
make clean-pyc        # Remove Python cache files
```

### Database Migrations

```bash
# Initialize Aerich (first time only)
aerich init -t app.core.db.TORTOISE_ORM

# Initialize database tables
aerich init-db

# Create a new migration after model changes
aerich migrate --name "description_of_changes"

# Apply pending migrations
aerich upgrade

# Rollback last migration
aerich downgrade
```

### Running Tests

```bash
# Run all tests
make test

# Run with coverage
pytest --cov=app tests/

# Run specific test file
pytest tests/test_auth.py -v
```

### Code Formatting

```bash
# Format code
make format

# Check linting
make lint
```

## Adding New Features

### 1. Create a new feature module

```
app/features/your_feature/
├── __init__.py
├── model.py          # ORM model
├── schemas.py        # Pydantic schemas
├── service.py        # Business logic
├── repository.py     # Data access (optional)
└── v1/
    ├── __init__.py
    └── routes.py     # API endpoints
```

### 2. Register routes

In `app/api/v1/__init__.py`:
```python
from app.features.your_feature.v1.routes import router as your_feature_router

api_v1_router.include_router(
    your_feature_router,
    prefix="/your-feature",
    tags=["Your Feature"]
)
```

### 3. Register model for migrations

In `app/core/db.py`, add your model to `TORTOISE_ORM["apps"]["models"]["models"]`.

## Docker

### Build and run

```bash
# Build images
docker-compose build

# Start services
docker-compose up -d

# View logs
docker-compose logs -f api

# Stop services
docker-compose down

# Stop and remove volumes
docker-compose down -v
```

### Production deployment

The Dockerfile uses multi-stage builds for optimized images:
- Stage 1: Build dependencies
- Stage 2: Production runtime with non-root user

In production, the container runs with Gunicorn + Uvicorn workers for better performance.

## Architecture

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
```

### Design Patterns

- **Factory Pattern** - Settings factory for environment configs
- **Repository Pattern** - Data access abstraction
- **Dependency Injection** - FastAPI's DI system for auth
- **Service Layer** - Business logic encapsulation

## Troubleshooting

### Common Issues

**Database connection failed:**
- Check if PostgreSQL is running
- Verify `DATABASE_URL` in your `.env` file
- Ensure the database exists

**Permission denied on Docker files:**
```bash
sudo chown -R $USER:$USER .
```

**Migration errors:**
- Ensure database is accessible
- Check if Aerich is initialized: `aerich init-db`

## Contributing

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/amazing-feature`)
3. Commit your changes (`git commit -m 'Add amazing feature'`)
4. Push to the branch (`git push origin feature/amazing-feature`)
5. Open a Pull Request

## License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.
