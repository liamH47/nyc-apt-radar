# Observability

## Custom application metrics

Exposed by `processor`/`auditor` at `:9100`/`:9101` (`prometheus_client`); one-shot `worker` jobs
push these to `pushgateway` on exit since Prometheus can't scrape a container that's already gone.

| Metric | Type | Labels | Purpose |
|---|---|---|---|
| `apartment_pipeline_stage_duration_seconds` | Histogram | `stage` | fetch/scrape/enrich/process/audit/notify timing |
| `apartment_listings_fetched_total` | Counter | `source`, `status` | RentCast/scrape volume + error rate |
| `apartment_listings_new_total` / `_updated_total` | Counter | `source` | churn signal |
| `apartment_scrape_blocked_total` | Counter | `source` | did tier-2 scraping get blocked tonight |
| `apartment_audit_requests_total` | Counter | `backend` (`ollama`/`claude`) | hybrid LLM usage split |
| `apartment_audit_fallback_total` | Counter | — | Ollama -> Claude fallback rate (should stay low) |
| `apartment_audit_latency_seconds` | Histogram | `backend` | Ollama vs Claude latency comparison |
| `apartment_audit_flags_total` | Counter | `flag_type` | scam/dup/missing-info trend |
| `apartment_llm_cost_estimate_usd_total` | Counter | — | running Claude spend estimate |
| `apartment_disk_usage_bytes` | Gauge | `volume` | pushed daily by a housekeeping job |
| `apartment_pipeline_run_status` | Gauge | — | 1=success / 0.5=partial / 0=fail, pushed at end of run |

## Infra metrics (off-the-shelf exporters)

- `postgres-exporter` -> `pg_up`, `pg_stat_database_*`, table sizes.
- `redis-exporter` -> `redis_up`, stream length, memory used.
- `cadvisor` -> per-container CPU/mem, `container_last_seen` (restart/OOM detection). Verify
  Day 1 it behaves under Docker Desktop/WSL2 — if flaky, fall back to a script polling
  `docker stats --no-stream` into `pushgateway`.

## Grafana dashboards

1. **Pipeline Health** — run status timeline, stage duration heatmap, 14-day success/failure
   count, error rate.
2. **Data Ingestion** — listings fetched/day by source, new vs. updated vs. unchanged,
   scrape-blocked events, RentCast quota-used-vs-50/month gauge.
3. **LLM Audit** — Ollama vs Claude split, fallback rate over time, p50/p95 latency by backend,
   flags-by-type, cumulative estimated Claude spend.
4. **Infra/Container Health** — restarts, CPU/mem per container, volume growth (the disk-risk
   story made visible), Redis stream backlog depth.
5. *(Stretch)* **Apartment Insights** — top-matching listings by composite score, price trend per
   neighborhood, parking-ease vs transit-proximity scatter.

Follow the `dataviz` skill's palette/contrast guidance when building panels — consistent
categorical colors for `source`/`backend`/`flag_type`, sequential scale for scores, light/dark
parity — since these dashboards are the interview artifact.
