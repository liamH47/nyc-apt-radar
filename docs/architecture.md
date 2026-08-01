# Architecture

## Goal

Run unattended for two weeks (Aug 4–18, 2026), pulling NYC apartment data nightly, auditing it
with an LLM, and producing enough telemetry to answer "did this actually work while I was gone?"
without logging into anything.

## Data flow

```
ofelia (in-compose scheduler, docker.sock job-exec)
   -> worker (one-shot jobs: fetch_rentcast / scrape_aggregates / load_enrichment / notify)
      -> Redis Streams (XADD listings.raw)
         -> processor (consumer group, validate+upsert) -> Postgres
            -> Redis Streams (XADD listings.pending_audit)
               -> auditor (consumer): Ollama first (qwen3:14b) -> Claude fallback (claude-haiku-4-5)
                  -> Postgres (audit_flags)
   all services expose /metrics or push to pushgateway -> Prometheus -> Grafana
   notify.py posts a daily Discord summary from pipeline_runs
```

## Why Redis Streams

`XADD` + consumer groups give at-least-once delivery with per-consumer offsets and crash
recovery via `XPENDING`/`XCLAIM` — if `processor` or `auditor` dies mid-run, unacked entries are
redelivered rather than lost. The same Redis instance doubles as a cache (e.g. GTFS stop data)
so `load_enrichment` doesn't refetch static data every run.

## Why ofelia over Windows Task Scheduler

Task Scheduler is invisible to `docker-compose.yml`, needs stored Windows credentials to run
while logged out, and doesn't restart alongside the rest of the stack the way
`restart: unless-stopped` containers do. `ofelia` is a small scheduler container that
`docker exec`s into `worker` on a cron-like schedule, keeping scheduling inside the containerized
system. Surviving a host reboot is handled separately by Docker Desktop's "start on login" plus
per-container restart policies.

## Services (see `docker-compose.yml`)

| Service | Role |
|---|---|
| `postgres` | system of record |
| `redis` | stream + cache |
| `ollama` | local LLM, GPU passthrough |
| `worker` | idle container; ofelia `job-exec`s into it to run the one-shot jobs |
| `processor` | consumes `listings.raw`, validates, writes Postgres |
| `auditor` | consumes `listings.pending_audit`, Ollama-then-Claude, writes `audit_flags` |
| `pushgateway` | landing zone for one-shot job metrics (Prometheus can't scrape a container that already exited) |
| `prometheus` | scrape + 30-day retention |
| `grafana` | dashboards |
| `postgres-exporter` / `redis-exporter` / `cadvisor` | infra metrics |
| `ofelia` | cron-like scheduler |

## One root Dockerfile, three build targets

`worker`, `processor`, and `auditor` share nearly all Python dependencies, so a single
multi-stage `Dockerfile` has a shared `uv sync` base stage and one final stage per service,
selected via `docker-compose.yml`'s `build.target`. This mirrors `mtg-calc`'s single-root-Dockerfile
convention while avoiding tripling the dependency-install layer across three separate Dockerfiles.

## Deliberate deviation from `mtg-calc` conventions

`mtg-calc` enforces `--cov-fail-under=100`. This project targets **80%**, because it integrates
three external systems (RentCast, scrapers, Ollama/Claude) whose failure paths are legitimately
hard to hit at 100% without excessive mocking. The 80% floor must still cover the fallback/error
paths explicitly (scrape-blocked, Ollama-timeout -> Claude) — see `tests/test_scrapers.py` and
`tests/test_auditor.py`.
