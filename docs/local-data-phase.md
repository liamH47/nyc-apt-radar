# Local data phase

**Status: temporary.** Written during a window where Docker/WSL2 couldn't be installed on the
build machine (no admin rights available remotely). Everything in this doc goes away once Docker
is back and `scripts/backfill_local_data_to_postgres.py` (contract specified below, not yet
written) has run once — it is not a permanent second architecture to maintain alongside Postgres.

## What's local-only vs. Postgres-ready

Two different things happened during this window, and they're not the same:

- **Genuinely local-only**: `app/local_pipeline.py` (Parquet I/O), and the five jobs under
  `app/jobs/` listed below. These import pandas, write to `data/`, and have no Postgres
  equivalent yet. They retire the moment the backfill script has run once.
- **Postgres-ready, just not applied yet**: migration `0002` (`db/migrations/versions/`),
  the matching `app/db/models.py` classes, and `docs/schema.md`. These are the real schema —
  written and offline-rendered (`uv run alembic upgrade head --sql`) without a live DB, exactly
  like migration `0001` was. They apply the moment Postgres exists; nothing about them is
  temporary or needs revisiting.

The compute logic in between — `app/services/scoring.py`, `app/services/geo.py`,
`app/services/normalize.py`, and the `fetch_x`/`compute_x` halves of every job below — imports
neither pandas nor the ORM. That split is deliberate (see "Job template" below): at cutover, only
the I/O layer changes, not the logic.

## Why Parquet instead of a local SQLite mirror of the schema

`app/db/models.py` is genuinely Postgres-specific (`JSONB`, `postgresql.UUID`,
`postgresql.ARRAY`, `gen_random_uuid()`). A SQLite-compatible variant would mean authoring and
maintaining a second schema for a phase that's explicitly temporary. Parquet carries zero schema
commitment — the real schema gets authored exactly once, in the migrations.

## Directory layout (`data/`, gitignored)

```
data/
  raw/<dataset>/<run_id>.parquet     # one timestamped file per run -- append-only, local
                                      # analog of a captured API response
  processed/<dataset>.parquet        # single "current" file, overwritten each run -- local
                                      # analog of a computed rollup table
  runs/manifest.jsonl                # local analog of pipeline_runs / pipeline_run_events
```

Written/read only through `app/local_pipeline.py`'s `write_snapshot` / `read_latest_snapshot` —
nothing else touches `data/` directly. `read_latest_snapshot` normalizes Parquet's `NaN` back to
Python `None` for any column that mixes `None` with real floats (pandas has no way to represent
`None` in a float64 column, so it silently becomes `NaN` on write); every reader downstream
depends on real `None` for its `is None` checks, so this normalization is load-bearing, not
cosmetic.

Requires the `localdata` dependency group: `uv sync --group localdata` (pandas, pyarrow,
pandas-stubs, pyproj). Kept separate from the default dependency set deliberately — none of it
belongs in the eventual production container image.

## Job template

Every job under `app/jobs/load_*.py` and `compute_local_neighborhood_scores.py` follows the same
three-part shape:

```python
def fetch_x(...) -> list[XRecord]: ...      # httpx calls (or, for compute_local_neighborhood_scores,
                                              # read_latest_snapshot calls) -- pure I/O
def compute_x_factor(records, neighborhoods) -> list[NeighborhoodFactorRow]: ...  # pure, unit-tested
def main() -> None: ...                      # orchestration only: start_local_run -> stage(...) ->
                                              # fetch -> compute -> write_snapshot -> log_event
```

`main()` is intentionally not unit-tested (consistent with how this repo has never unit-tested
job orchestration, Postgres-coupled or not) — everything it calls is tested independently.

## Running the local pipeline

In dependency order (`compute_local_neighborhood_scores` reads what the first three write; the
other two are independent):

```bash
uv sync --group localdata
python -m app.jobs.load_safety_and_noise        # -> neighborhood_factors_safety, neighborhood_factors_noise
python -m app.jobs.load_parking                  # -> neighborhood_parking_ease
python -m app.jobs.load_transit_connectivity     # -> neighborhood_factors_transit_connectivity,
                                                  #    neighborhood_commute_times
python -m app.jobs.compute_local_neighborhood_scores   # -> data/processed/neighborhood_scores.parquet

python -m app.jobs.load_market_stats             # -> rent_benchmarks, neighborhood_market_stats
                                                  # (Tier B -- no-ops with a warning unless
                                                  # RENTCAST_API_KEY is set; see below)
```

**What this does *not* cover**: per-listing scoring (`compute_value_score`,
`compute_wishlist_match_score`, `compute_composite_score` in `app/services/scoring.py`) needs
actual listing data, which only exists via `app/jobs/fetch_rentcast.py` — fully Postgres+Redis
coupled, can't run without Docker. Only neighborhood-level scoring is reachable this phase. The
listing-scoring functions themselves are built and unit-tested against synthetic `ListingFacts`;
they're just never invoked against anything real until Docker's back.

## Tier status (see the approved plan for full detail)

- **Tier A** (built, tested, run against real live NYC Open Data / MTA endpoints this session):
  `geo.py`, `normalize.py`, `local_pipeline.py`, `nyc_open_data.py`, `mta_gtfs.py`, `scoring.py`,
  `load_safety_and_noise.py`, `load_parking.py`, `load_transit_connectivity.py`,
  `compute_local_neighborhood_scores.py`, migration `0002` + `models.py` + `schema.md`,
  `job_hubs.yaml` + `seed.py`, the RentCast quota fix (`fetch_citywide` + `infra/ofelia/config.ini`
  cadence split).
- **Tier B** (built and tested against a **hand-built** fixture —
  `tests/fixtures/rentcast/market_stats_hand_built.json` — matching RentCast's published
  `/markets` schema, not a real captured response; no RentCast API key has been available this
  window): `RentCastClient.fetch_market_stats`, `app/jobs/load_market_stats.py`. Re-validate
  against one real captured response the moment a key exists, same spirit as
  `scripts/refresh_fixtures.py` did for the NYC Open Data datasets. Also **not yet scheduled** in
  `infra/ofelia/config.ini` — see `docs/data-sourcing-and-ethics.md` for why, and recompute the
  RentCast quota budget before adding it.
- **Tier C** (explicitly deferred, not attempted): walkability, Google Routes precise commute
  times, tree canopy, grocery access, PLUTO, air quality, off-street parking density, seasonal
  rent trends, school/amenity/"vibe" data. See the approved plan for why each was skipped.

## The neighborhood-identity seam

Every local-phase row type (`NeighborhoodFactorRow`, `NeighborhoodCommuteRow`,
`NeighborhoodParkingRow`, `RentBenchmarkRow`, `NeighborhoodMarketStatsRow` in `app/jobs/records.py`)
types `neighborhood_id` as `int | str`. During this phase it is always the neighborhood **name**
(there's no live Postgres to hand out a real integer id) — `load_neighborhood_geopoints()` in
`records.py` keys every `GeoPoint` by `row["name"]`. `app/services/scoring.py`'s
`NeighborhoodFactors.neighborhood_id` stays a strict `int`, deliberately: it's the real
Postgres-shaped dataclass, and `compute_local_neighborhood_scores.py` passes it an unused
placeholder (`_UNUSED_NEIGHBORHOOD_ID = 0`) since that function never reads the field, only the
`*_score` fields — real identity is tracked externally as the local job's dict keys. This is the
one thing the backfill script has to resolve.

## Backfill script contract (`scripts/backfill_local_data_to_postgres.py`, not yet written)

Specified now so implementing it later is mechanical, not a redesign:

1. Open one real `PipelineRun` (`app/pipeline_run.py`, real UUID) — every backfilled row gets
   this single `run_id`. The local phase's many `LocalRun.run_id` timestamp strings (one per job
   invocation) do **not** carry over; only the *latest* snapshot of each dataset survives the
   backfill, matching `read_latest_snapshot`'s existing "latest only" semantics. Local run-by-run
   history is not preserved.
2. For each dataset, `read_latest_snapshot(dataset, layer=...)` — `raw` for the five
   `neighborhood_factors_*` / `neighborhood_commute_times` / `neighborhood_parking_ease` /
   `rent_benchmarks` / `neighborhood_market_stats` datasets, `processed` for
   `neighborhood_scores`.
3. **Resolve neighborhood name -> real integer id** by querying `Neighborhood` for
   `(borough, name)` (the existing `UNIQUE(borough, name)` constraint) and building a
   `dict[str, int]` — do not join on `name` alone; nothing about this seed set guarantees
   name-uniqueness across boroughs as a long-term invariant, even though today's 11 don't collide.
   Any row whose neighborhood name doesn't resolve gets logged and skipped, not guessed at.
4. Bulk-upsert with `sqlalchemy.dialects.postgresql.insert(...).on_conflict_do_update(...)`, same
   pattern as `db/seed/seed.py::seed_neighborhoods` and `app/services/processor.py` already use.
   Conflict targets are each table's real `UNIQUE` constraint from migration `0002` (e.g.
   `neighborhood_factors`: `(neighborhood_id, run_id, factor_type)`) — since this script always
   opens a fresh `run_id`, first-run conflicts are only possible if the script itself is re-run
   against the same `PipelineRun`, which is the idempotency case `on_conflict_do_update` covers.
5. `neighborhood_parking_ease`'s `NeighborhoodParkingRow` doesn't map to a migration-`0002` table
   at all — it feeds `neighborhood_scores.parking_ease_score` directly (see the row type's
   docstring in `records.py`), so this step writes into the pre-existing `neighborhood_scores`
   row for that `(neighborhood_id, run_id)`, not a new table.
6. Log a summary event and exit non-zero on any unresolved neighborhood or write failure —
   circuit-breaker-not-crash still applies, but a backfill that silently drops data is worse than
   one that fails loudly, since there's no "next night" to self-correct on for a one-time script.

## Resuming after Docker's back

1. Run the backfill script above once.
2. Delete `data/` (or leave it — it's gitignored and now redundant).
3. Retire `app/local_pipeline.py` and the local-only bits of each `load_*.py` job's `main()`;
   swap their orchestration to the real `app/pipeline_run.py` + Postgres session pattern already
   used by `app/jobs/fetch_rentcast.py` / `load_enrichment.py`. The `fetch_x`/`compute_x` pure
   functions do not change.
4. Wire `app/jobs/compute_local_neighborhood_scores.py`'s logic into the real nightly pipeline
   (an `ofelia` entry, following the existing stagger convention in `infra/ofelia/config.ini`).
5. Remove the `localdata` dependency group once nothing imports pandas anymore.
