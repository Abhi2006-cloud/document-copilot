# ==============================================================================
# Multi-stage production Dockerfile for Document Copilot Backend
# Stage 1: Build virtual environment with uv
# ==============================================================================
FROM python:3.12-slim-bookworm AS builder

# Install uv binary from official Astral image
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

WORKDIR /app

ENV UV_COMPILE_BYTECODE=1
ENV UV_LINK_MODE=copy
ENV PYTHONUNBUFFERED=1

# Copy project manifests first for dependency layer caching
COPY pyproject.toml uv.lock ./

# Install locked dependencies into /app/.venv without development dependencies
RUN uv sync --frozen --no-install-project --no-dev

# Copy source code, alembic migrations, and configuration
COPY app ./app
COPY alembic ./alembic
COPY alembic.ini ./

# Install the application package itself into the virtual environment
RUN uv sync --frozen --no-dev

# ==============================================================================
# Stage 2: Minimal runtime image without build tooling, executing as non-root
# ==============================================================================
FROM python:3.12-slim-bookworm AS runner

# Create a non-root group and user (UID/GID 10001)
RUN groupadd -g 10001 appgroup && \
    useradd -u 10001 -g appgroup -s /sbin/nologin -d /app appuser

WORKDIR /app

# Copy the prepared virtual environment and application code from the builder stage
COPY --from=builder --chown=appuser:appgroup /app /app

# Ensure runtime uses the isolated virtual environment
ENV PATH="/app/.venv/bin:$PATH"
ENV PYTHONUNBUFFERED=1
ENV PORT=8080

# Switch to non-root user
USER appuser

EXPOSE 8080

# Launch Uvicorn web server directly.
# Notice: Alembic migrations are intentionally excluded from container startup
# to prevent startup race conditions and cold-start timeouts.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080}"]
