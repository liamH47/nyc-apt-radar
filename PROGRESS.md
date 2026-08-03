# Progress

Maintained by hand at each work session's checkpoint — this is the narrative status the deployed
status page renders alongside live CI numbers. See `docs/local-data-phase.md` for full
implementation detail.

**Last updated:** 2026-08-03 — remote session, Docker unavailable (traveling, no admin access to
the build machine). Working the neighborhood-data / scoring plan while infra work is on hold.

## Where things stand

Docker/WSL2 can't be installed remotely, so `docker-compose.yml`'s full pipeline (Postgres,
Redis, Ollama, Grafana) is **on hold** until back at the machine in person. In the meantime, all
work has gone into the neighborhood-data and scoring side of the project, running against real
free/no-auth NYC data sources through a temporary local-Parquet staging layer instead of Postgres.

## Tier A — done

Built, tested, and run for real against live data this session (11/11 tracked neighborhoods,
zero errors):

- **Neighborhood factors**: safety (NYPD complaint density), noise (311 complaints), parking
  ease (DOT regulation signs + meters), transit connectivity (GTFS station density + subway
  ridership), and per-job-hub commute proxies (straight-line decay, not real routing yet).
- **Composite neighborhood scoring** — one score per neighborhood from a weighted blend of the
  above, fully unit-tested (98% coverage on the scoring engine itself).
- **Schema**: migration for the new tables, ORM models, and docs all in sync and verified to
  render offline.
- **A real bug fix**: RentCast's free-tier quota (50 calls/month) was going to blow through in
  about 4 days at the pipeline's original call pattern — caught and fixed before it ever ran for
  real.

## Tier B — built, blocked on a credential

- **Rent-by-bedroom-count and listing-velocity data** (RentCast's `/markets` endpoint) — client
  and job are written and tested against a fixture matching RentCast's `published` schema, since
  there's no API key available to test the real thing yet. Will get re-validated against a real
  response the moment a key exists.

## Tier C — deliberately deferred

Walkability, precise Google-Routes commute times, tree canopy, grocery access, and a few other
factors were researched and explicitly not attempted this window — either no reliable free data
source exists, or they need a credential/signup that doesn't exist yet. Not forgotten, just not
guessed at.

## What's next

- Get a RentCast API key -> validate Tier B for real, wire `load_market_stats` into the schedule.
- Once back at the machine: install Docker, run the backfill script (contract already specified
  in `docs/local-data-phase.md`) to move everything from local Parquet into real Postgres, then
  resume the original infra build-out.
