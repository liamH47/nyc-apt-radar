# NYC Apartment Radar

An unattended, containerized data pipeline that hunts NYC apartment listings nightly, enriches
them with public transit/parking data, and audits them with a hybrid local/cloud LLM setup
(Ollama on a local GPU, falling back to Claude on timeout/error). Built to run for two straight
weeks without anyone watching it, with Prometheus/Grafana observability as the receipts.

Portfolio project — see [`docs/architecture.md`](docs/architecture.md) for the full design and
[`docs/data-sourcing-and-ethics.md`](docs/data-sourcing-and-ethics.md) for the scraping policy.

## Stack

- Python 3.13, [uv](https://docs.astral.sh/uv/) for dependency management
- Postgres (system of record), Redis Streams (queue + cache)
- Ollama (`qwen3:14b`) primary auditor, Claude (`claude-haiku-4-5`) fallback
- Prometheus + Grafana, `ofelia` for in-compose scheduling
- Docker Compose, multi-stage root `Dockerfile`

## Status

Early scaffold — see `docs/deployment-runbook.md` once the stack is up for operational details.

## Local development

```bash
uv sync
cp .env.example .env   # fill in RENTCAST_API_KEY, ANTHROPIC_API_KEY, DISCORD_WEBHOOK_URL
docker compose up -d
```

Requires Docker Desktop with WSL2 backend and GPU support enabled for the `ollama` service.
