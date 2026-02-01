# compose/celery/Dockerfile
# Celery worker and beat container

# ───── Stage 1: Build stage ─────
FROM python:3.10-slim-bookworm AS builder

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /build

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
       build-essential \
       libpq-dev \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

COPY ./requirements.txt .
RUN pip install --upgrade pip && pip install --prefix=/install -r requirements.txt


# ───── Stage 2: Production stage ─────
FROM python:3.10-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

# Create celery user
RUN addgroup --system celery \
    && adduser --system --ingroup celery celery

# Install runtime dependencies
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
       libpq-dev \
       netcat-openbsd \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

# Set working directory
ENV APP_HOME=/app
WORKDIR $APP_HOME

# Copy installed packages
COPY --from=builder /install /usr/local

# Copy scripts
COPY ./compose/celery/worker_start /worker_start
COPY ./compose/celery/beat_start /beat_start

RUN sed -i 's/\r$//g' /worker_start && chmod +x /worker_start && chown celery /worker_start
RUN sed -i 's/\r$//g' /beat_start && chmod +x /beat_start && chown celery /beat_start

# Copy app source code
COPY ./app $APP_HOME/app
COPY ./pyproject.toml $APP_HOME/pyproject.toml

# Give ownership to celery user
RUN chown -R celery:celery $APP_HOME

# Switch to non-root user
USER celery
