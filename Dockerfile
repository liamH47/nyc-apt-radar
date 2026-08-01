# syntax=docker/dockerfile:1

FROM python:3.13-slim AS base
RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /usr/local/bin/
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-install-project --no-dev
COPY app ./app
COPY db ./db
RUN uv sync --frozen --no-dev
ENV PATH="/app/.venv/bin:$PATH"
RUN useradd --create-home --uid 1000 appuser && chown -R appuser:appuser /app
USER appuser

FROM base AS worker
ENTRYPOINT ["python", "-m"]
CMD ["app.jobs.fetch_rentcast"]

FROM base AS processor
CMD ["python", "-m", "app.services.processor"]

FROM base AS auditor
CMD ["python", "-m", "app.services.auditor"]
