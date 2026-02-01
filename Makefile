    # ──────────────────────────────────────────────────────────────────────────────
# FastAPI Backend Service Boilerplate - Makefile
# ──────────────────────────────────────────────────────────────────────────────

# Variables
PYTHON = python3
PIP = pip3
APP_MODULE = app.main:app
UVICORN = uvicorn
ENV_FILE ?= .env.dev

.PHONY: help install dev-install format lint run run-dev run-test run-prod test \
        migrate upgrade-db downgrade-db init-db clean docker-up docker-down docker-clean docker-logs docker-init-db \
        celery-worker celery-beat celery-flower docker-up-brokers docker-down-brokers

# ──────────────────────────────────────────────────────────────────────────────
# Help
# ──────────────────────────────────────────────────────────────────────────────

help:
	@echo "FastAPI Backend Service Boilerplate"
	@echo ""
	@echo "Usage: make [target]"
	@echo ""
	@echo "Setup:"
	@echo "  install        Install production dependencies"
	@echo "  dev-install    Install development dependencies"
	@echo ""
	@echo "Development:"
	@echo "  run-dev        Run development server with hot reload"
	@echo "  run-test       Run with test configuration"
	@echo "  run-prod       Run with production configuration"
	@echo "  format         Format code with black and isort"
	@echo "  lint           Lint code with flake8"
	@echo "  test           Run test suite"
	@echo ""
	@echo "Database:"
	@echo "  init-db        Initialize database with Aerich"
	@echo "  migrate        Create new migration"
	@echo "  upgrade-db     Apply pending migrations"
	@echo "  downgrade-db   Rollback last migration"
	@echo ""
	@echo "Celery:"
	@echo "  celery-worker  Start Celery worker locally"
	@echo "  celery-beat    Start Celery Beat scheduler locally"
	@echo "  celery-flower  Start Flower monitoring (install flower first)"
	@echo ""
	@echo "Docker:"
	@echo "  docker-up      Start all services (API, DB, Redis, Celery)"
	@echo "  docker-down    Stop all services"
	@echo "  docker-clean   Stop and remove everything (volumes, images)"
	@echo "  docker-build   Build Docker images"
	@echo "  docker-logs    View container logs"
	@echo "  docker-init-db Initialize database (first time setup)"
	@echo "  docker-up-brokers    Start with RabbitMQ and Kafka"
	@echo "  docker-down-brokers  Stop all services including brokers"
	@echo ""
	@echo "Cleanup:"
	@echo "  clean          Remove cache and temp files"

# ──────────────────────────────────────────────────────────────────────────────
# Installation
# ──────────────────────────────────────────────────────────────────────────────

install:
	@echo "Installing dependencies..."
	@$(PIP) install --upgrade pip
	@$(PIP) install -r requirements.txt

dev-install:
	@echo "Installing development dependencies..."
	@$(PIP) install --upgrade pip
	@$(PIP) install -r requirements.txt
	@$(PIP) install black isort flake8 pytest-cov

freeze:
	@$(PIP) freeze > requirements.txt

# ──────────────────────────────────────────────────────────────────────────────
# Code Quality
# ──────────────────────────────────────────────────────────────────────────────

format:
	@echo "Formatting code..."
	@black app tests
	@isort app tests

lint:
	@echo "Linting code..."
	@flake8 app --max-line-length=120 --exclude=__pycache__

# ──────────────────────────────────────────────────────────────────────────────
# Run Commands
# ──────────────────────────────────────────────────────────────────────────────

run:
	@echo "Running server with $(ENV_FILE)..."
	@ENVIRONMENT=$(shell grep ENVIRONMENT $(ENV_FILE) | cut -d '=' -f2) \
		$(PYTHON) -m $(UVICORN) $(APP_MODULE) --reload --host 0.0.0.0 --port 8000

run-dev:
	@make run ENV_FILE=.env.dev

run-test:
	@make run ENV_FILE=.env.test

run-prod:
	@make run ENV_FILE=.env.prod

# ──────────────────────────────────────────────────────────────────────────────
# Testing
# ──────────────────────────────────────────────────────────────────────────────

test:
	@echo "Running tests..."
	@ENVIRONMENT=test pytest -v

test-cov:
	@echo "Running tests with coverage..."
	@ENVIRONMENT=test pytest --cov=app --cov-report=term-missing tests/

# ──────────────────────────────────────────────────────────────────────────────
# Database Migrations (Aerich)
# ──────────────────────────────────────────────────────────────────────────────

init-db:
	@echo "Initializing database..."
	@aerich init-db

migrate:
	@echo "Creating migration..."
	@aerich migrate

upgrade-db:
	@echo "Applying migrations..."
	@aerich upgrade

downgrade-db:
	@echo "Rolling back migration..."
	@aerich downgrade

migrate-and-upgrade:
	@make migrate
	@make upgrade-db

# ──────────────────────────────────────────────────────────────────────────────
# Celery
# ──────────────────────────────────────────────────────────────────────────────

celery-worker:
	@echo "Starting Celery worker..."
	@ENVIRONMENT=$(shell grep ENVIRONMENT $(ENV_FILE) | cut -d '=' -f2) \
		celery -A app.core.celery_app worker --loglevel=info --concurrency=4 --queues=celery,periodic

celery-beat:
	@echo "Starting Celery Beat..."
	@ENVIRONMENT=$(shell grep ENVIRONMENT $(ENV_FILE) | cut -d '=' -f2) \
		celery -A app.core.celery_app beat --loglevel=info

celery-flower:
	@echo "Starting Flower monitoring..."
	@ENVIRONMENT=$(shell grep ENVIRONMENT $(ENV_FILE) | cut -d '=' -f2) \
		celery -A app.core.celery_app flower --port=5555

# ──────────────────────────────────────────────────────────────────────────────
# Docker
# ──────────────────────────────────────────────────────────────────────────────

docker-up:
	@echo "Starting Docker services..."
	@UID=$$(id -u) GID=$$(id -g) docker-compose up -d

docker-init-db:
	@echo "Initializing database with Aerich (first time setup)..."
	@UID=$$(id -u) GID=$$(id -g) docker-compose exec api aerich init -t app.core.db.TORTOISE_ORM
	@UID=$$(id -u) GID=$$(id -g) docker-compose exec api aerich init-db
	@echo "Database initialized successfully!"

docker-down:
	@echo "Stopping Docker services..."
	@docker-compose down

docker-clean:
	@echo "Stopping and removing all Docker resources (containers, volumes, images)..."
	@docker-compose down -v --rmi all --remove-orphans
	@echo "Docker cleanup complete!"

docker-build:
	@echo "Building Docker images..."
	@UID=$$(id -u) GID=$$(id -g) docker-compose build

docker-logs:
	@docker-compose logs -f

docker-shell:
	@docker-compose exec api /bin/bash

docker-up-brokers:
	@echo "Starting all services with message brokers..."
	@UID=$$(id -u) GID=$$(id -g) docker-compose -f docker-compose.yml -f docker-compose.brokers.yml up -d

docker-down-brokers:
	@echo "Stopping all services including brokers..."
	@docker-compose -f docker-compose.yml -f docker-compose.brokers.yml down

docker-celery-logs:
	@docker-compose logs -f celery-worker celery-beat

# ──────────────────────────────────────────────────────────────────────────────
# Cleanup
# ──────────────────────────────────────────────────────────────────────────────

clean:
	@echo "Cleaning up..."
	@find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	@find . -type f -name "*.pyc" -delete 2>/dev/null || true
	@find . -type f -name "*.pyo" -delete 2>/dev/null || true
	@find . -type d -name ".pytest_cache" -exec rm -rf {} + 2>/dev/null || true
	@find . -type d -name ".mypy_cache" -exec rm -rf {} + 2>/dev/null || true
	@rm -rf htmlcov/ .coverage 2>/dev/null || true
	@echo "Done."
