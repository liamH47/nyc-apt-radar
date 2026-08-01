# Deployment runbook

**Status: draft — will be completed on the Day 4 hardening pass, before the stack is left
unattended Aug 4–18.** Sections marked TODO are not yet actionable.

## Host prerequisites

- Docker Desktop with the WSL2 backend, GPU support enabled for the `ollama` service.
- `.env` populated from `.env.example` (RentCast key, Anthropic key, Discord webhook, DB/Redis
  URLs, Grafana admin password).

## Bringing the stack up

```bash
docker compose up -d
```

## "Safe to leave unattended" checklist (complete before Aug 4)

- [ ] Windows Update paused for the vacation window (Settings -> Windows Update -> Pause updates).
- [ ] Power plan set to never sleep while plugged in; hibernate disabled.
- [ ] Docker Desktop set to start on login, auto-update checks disabled for the window.
- [ ] Windows session stays logged in (Docker Desktop needs an active session on Windows).
- [ ] All compose services on `restart: unless-stopped`.
- [ ] Prometheus retention capped (`--storage.tsdb.retention.time=30d`), Docker `json-file` log
      driver capped with `max-size`/`max-file`.
- [ ] Full cold-start test: `docker compose down && docker compose up -d` from nothing, not just
      from a running state — this is what an unplanned reboot would actually exercise.
- [ ] All four chaos-test scenarios below pass.
- [ ] CI green on `main`.
- [ ] Discord webhook confirmed delivering a real daily summary (not just unit-tested).
- [ ] RentCast quota usage checked against the 50/month budget after all build-day testing.

## Chaos test scenarios (run in order, all must pass)

1. `docker kill processor` mid-run -> confirm it restarts and no listings are lost (Redis
   consumer group redelivers unacked entries via `XPENDING`/`XCLAIM`).
2. Force a scrape target to return 403/blocked -> confirm `apartment_scrape_blocked_total`
   increments and the run still completes.
3. `docker stop ollama` -> confirm `auditor` falls through to Claude within
   `OLLAMA_TIMEOUT_SECONDS` and `apartment_audit_fallback_total` increments, run still succeeds.
4. Put the machine to sleep deliberately for 15+ minutes with the stack running, wake it, confirm
   containers are healthy and the next scheduled job still fires. **Do not skip this one** — it's
   the actual gate for leaving the machine for two weeks.

## What "checking on it" looks like while away

There is no remote access configured for this build (explicit scope decision — see
`docs/architecture.md`). The honest answer to "how do I check on it from vacation" is: you don't,
you find out when you're back and read the Grafana history and the fourteen Discord summaries.
Remote access (e.g. Tailscale + a read-only Grafana tunnel) is a stretch goal, not required for
the MVP.

## Rollback / recovery

TODO once the stack exists: document `docker compose restart <service>`, how to replay a failed
night's ingestion manually, and how to interpret a `status='failed'` row in `pipeline_runs`.
