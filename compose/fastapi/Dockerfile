#compose/fastapi/Dockerfile
# ───── Stage 1: Build stage ─────
FROM python:3.10.4-slim-buster AS builder

# Set environment variables
ENV PYTHONDONTWRITEBYTECODE 1
ENV PYTHONUNBUFFERED 1

WORKDIR /build

# Install system dependencies required only for building
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
       build-essential \
       libpq-dev \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

# Install python dependencies into /install
COPY ./requirements.txt .
RUN pip install --upgrade pip && pip install --prefix=/install -r requirements.txt


# ───── Stage 2: Production stage ─────
FROM python:3.10.4-slim-buster

# Set environment variables
ENV PYTHONDONTWRITEBYTECODE 1
ENV PYTHONUNBUFFERED 1

# Create application user
RUN addgroup --system fastapi \
    && adduser --system --ingroup fastapi fastapi

# Install system dependencies (only runtime needed)
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
       libpq-dev \
       telnet netcat \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

# Set working directory
ENV APP_HOME=/home/user-auth-service
WORKDIR $APP_HOME

# Copy only the installed packages
COPY --from=builder /install /usr/local

# Copy scripts
COPY ./compose/fastapi/entrypoint /entrypoint
COPY ./compose/fastapi/start /start

RUN sed -i 's/\r$//g' /entrypoint && chmod +x /entrypoint && chown fastapi /entrypoint
RUN sed -i 's/\r$//g' /start && chmod +x /start && chown fastapi /start

# Copy app source code
COPY ./app $APP_HOME/app
COPY ./migrations $APP_HOME/migrations
COPY ./pyproject.toml $APP_HOME/pyproject.toml

# Give ownership to fastapi user
RUN chown -R fastapi:fastapi $APP_HOME

# Switch to non-root user
USER fastapi

# Entrypoint
ENTRYPOINT ["/entrypoint"]
