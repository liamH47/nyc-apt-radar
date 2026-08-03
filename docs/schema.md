# Schema

Managed by Alembic (`db/migrations/`). This is the reference DDL the migrations should
implement; treat this file as the source of truth if it and the migrations ever drift.

```sql
-- Reference/dimension data
neighborhoods (
  id SERIAL PRIMARY KEY,
  borough TEXT NOT NULL,
  name TEXT NOT NULL,
  centroid_lat NUMERIC, centroid_lon NUMERIC,
  zip_codes TEXT[],             -- added in migration 0002
  created_at TIMESTAMPTZ DEFAULT now(),
  UNIQUE (borough, name)
)

job_hubs (                      -- NYC tech-employment clusters, added in migration 0002
  id SERIAL PRIMARY KEY,
  name TEXT UNIQUE NOT NULL,
  borough TEXT NOT NULL,
  lat NUMERIC NOT NULL, lon NUMERIC NOT NULL,
  category TEXT NOT NULL,
  created_at TIMESTAMPTZ DEFAULT now()
)

wishlist_criteria (             -- personal apartment-hunt wishlist
  id SERIAL PRIMARY KEY,
  label TEXT NOT NULL,
  weight NUMERIC NOT NULL DEFAULT 1.0,
  rule JSONB NOT NULL,          -- e.g. {"min_bedrooms":1,"max_price_cents":320000,"dishwasher":true}
  active BOOLEAN DEFAULT true
)

transit_stations (              -- loaded from MTA GTFS static, weekly refresh
  id SERIAL PRIMARY KEY,
  gtfs_stop_id TEXT UNIQUE NOT NULL,
  name TEXT NOT NULL,
  lat NUMERIC NOT NULL, lon NUMERIC NOT NULL,
  routes TEXT[]
)

parking_regulations (           -- from NYC DOT open data
  id SERIAL PRIMARY KEY,
  neighborhood_id INT REFERENCES neighborhoods(id),
  source_dataset TEXT NOT NULL,
  regulation_type TEXT,
  raw JSONB,
  loaded_at TIMESTAMPTZ DEFAULT now()
)

-- Pipeline run metadata (the observability spine)
pipeline_runs (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  run_date DATE NOT NULL,
  started_at TIMESTAMPTZ NOT NULL,
  finished_at TIMESTAMPTZ,
  status TEXT NOT NULL CHECK (status IN ('running','success','partial_failure','failed')),
  stage_timings JSONB,          -- {"fetch_rentcast_s": 4.2, "scrape_s": 11.8, ...}
  records_fetched_rentcast INT DEFAULT 0,
  records_scraped INT DEFAULT 0,
  records_enriched INT DEFAULT 0,
  records_audited INT DEFAULT 0,
  ollama_used_count INT DEFAULT 0,
  claude_fallback_count INT DEFAULT 0,
  error_summary TEXT
)

pipeline_run_events (           -- structured event log, queryable for interviews
  id BIGSERIAL PRIMARY KEY,
  run_id UUID REFERENCES pipeline_runs(id),
  stage TEXT NOT NULL,
  level TEXT NOT NULL CHECK (level IN ('info','warn','error')),
  message TEXT NOT NULL,
  created_at TIMESTAMPTZ DEFAULT now()
)

-- Core listings data
listings (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  external_id TEXT NOT NULL,
  source TEXT NOT NULL CHECK (source IN ('rentcast','craigslist_agg','streeteasy_agg')),
  neighborhood_id INT REFERENCES neighborhoods(id),
  address TEXT, unit TEXT,
  lat NUMERIC, lon NUMERIC,
  bedrooms NUMERIC, bathrooms NUMERIC, sqft INT,
  current_price_cents INT,
  listing_url TEXT,
  first_seen_at TIMESTAMPTZ DEFAULT now(),
  last_seen_at TIMESTAMPTZ DEFAULT now(),
  is_active BOOLEAN DEFAULT true,
  raw_payload JSONB,
  UNIQUE (source, external_id)
)

listing_price_history (         -- one row per (listing, run) snapshot
  id BIGSERIAL PRIMARY KEY,
  listing_id UUID REFERENCES listings(id),
  run_id UUID REFERENCES pipeline_runs(id),
  price_cents INT,
  is_active BOOLEAN,
  observed_at TIMESTAMPTZ DEFAULT now(),
  UNIQUE (listing_id, run_id)
)

neighborhood_scrape_snapshots ( -- tier-2 low-risk aggregate scrape output
  id BIGSERIAL PRIMARY KEY,
  neighborhood_id INT REFERENCES neighborhoods(id),
  run_id UUID REFERENCES pipeline_runs(id),
  source TEXT NOT NULL,
  bedroom_type TEXT,
  listing_count INT,
  median_price_cents INT,
  scraped_at TIMESTAMPTZ DEFAULT now(),
  was_blocked BOOLEAN DEFAULT false   -- graceful-degradation flag
)

-- Tier-3 per-factor scores, one row per (neighborhood, run, factor_type) --
-- added in migration 0002. Narrow/long rather than more neighborhood_scores
-- columns because independent jobs (safety, noise, transit, ...) each
-- populate one factor_type and would otherwise race to read-modify-write
-- the same neighborhood_scores row. Only the composite scorer writes
-- neighborhood_scores, after all factor jobs for a run have completed.
neighborhood_factors (
  id BIGSERIAL PRIMARY KEY,
  neighborhood_id INT REFERENCES neighborhoods(id),
  run_id UUID REFERENCES pipeline_runs(id),
  factor_type TEXT NOT NULL CHECK (factor_type IN
    ('walkability','transit_connectivity','safety','noise','tree_canopy','grocery_access')),
  score NUMERIC,                -- 0-1, 1.0 always = better (see convention note below)
  raw_value NUMERIC,
  raw_unit TEXT,
  source_dataset TEXT,
  computed_at TIMESTAMPTZ DEFAULT now(),
  UNIQUE (neighborhood_id, run_id, factor_type)
)

neighborhood_commute_times (    -- per (neighborhood, job_hub) commute signal, added in migration 0002
  id BIGSERIAL PRIMARY KEY,
  neighborhood_id INT REFERENCES neighborhoods(id),
  job_hub_id INT REFERENCES job_hubs(id),
  run_id UUID REFERENCES pipeline_runs(id),
  method TEXT NOT NULL CHECK (method IN ('gtfs_proxy','google_routes')),
  transit_score NUMERIC,        -- 0-1 straight-line decay proxy; see app/jobs/load_transit_connectivity.py
  commute_minutes NUMERIC,      -- populated only once a Routes API key exists (method='google_routes')
  computed_at TIMESTAMPTZ DEFAULT now(),
  UNIQUE (neighborhood_id, job_hub_id, run_id, method)
)

rent_benchmarks (               -- rent by neighborhood + bedroom count, added in migration 0002
  id BIGSERIAL PRIMARY KEY,
  neighborhood_id INT REFERENCES neighborhoods(id),
  run_id UUID REFERENCES pipeline_runs(id),
  bedroom_type TEXT NOT NULL CHECK
    (bedroom_type IN ('studio','1br','2br','3br','4br','5br','6br_plus')),
  source TEXT NOT NULL CHECK (source IN ('rentcast_markets','census_acs','streeteasy_dashboard')),
  median_rent_cents INT, average_rent_cents INT,
  sample_size INT,
  period TEXT,                  -- e.g. '2026-07' -- source-reported period the benchmark covers
  loaded_at TIMESTAMPTZ DEFAULT now(),
  UNIQUE (neighborhood_id, bedroom_type, source, run_id)
)

neighborhood_market_stats (     -- listing velocity: volume + days-on-market, added in migration 0002
  id BIGSERIAL PRIMARY KEY,
  neighborhood_id INT REFERENCES neighborhoods(id),
  run_id UUID REFERENCES pipeline_runs(id),
  bedroom_type TEXT NOT NULL,
  source TEXT NOT NULL DEFAULT 'rentcast_markets',
  median_days_on_market NUMERIC, average_days_on_market NUMERIC,
  new_listings_count INT, total_listings_count INT,
  median_rent_cents INT, average_rent_cents INT,
  period TEXT,
  loaded_at TIMESTAMPTZ DEFAULT now(),
  UNIQUE (neighborhood_id, bedroom_type, run_id)
)

neighborhood_scores (           -- tier-3 composite scores, nightly
  id BIGSERIAL PRIMARY KEY,
  neighborhood_id INT REFERENCES neighborhoods(id),
  run_id UUID REFERENCES pipeline_runs(id),
  transit_proximity_score NUMERIC,
  parking_ease_score NUMERIC,
  -- Added in migration 0002, rolled up from neighborhood_factors by
  -- app/jobs/compute_local_neighborhood_scores.py (local phase) /
  -- its eventual Postgres equivalent:
  walkability_score NUMERIC,
  transit_connectivity_score NUMERIC,
  safety_score NUMERIC,
  noise_score NUMERIC,
  tree_canopy_score NUMERIC,
  grocery_access_score NUMERIC,
  overall_desirability_score NUMERIC,
  score_components JSONB,       -- per-factor breakdown backing overall_desirability_score
  computed_at TIMESTAMPTZ DEFAULT now()
)

listing_scores (                -- feature-match scoring against wishlist
  id BIGSERIAL PRIMARY KEY,
  listing_id UUID REFERENCES listings(id),
  run_id UUID REFERENCES pipeline_runs(id),
  wishlist_match_score NUMERIC,
  transit_score NUMERIC,
  parking_score NUMERIC,
  composite_score NUMERIC,
  value_score NUMERIC,          -- added in migration 0002 -- price vs. rent_benchmarks, see scoring.py
  score_components JSONB,       -- added in migration 0002
  computed_at TIMESTAMPTZ DEFAULT now()
)

-- LLM audit output
audit_flags (
  id BIGSERIAL PRIMARY KEY,
  listing_id UUID REFERENCES listings(id),
  run_id UUID REFERENCES pipeline_runs(id),
  flag_type TEXT NOT NULL CHECK (flag_type IN
    ('likely_duplicate','likely_scam','missing_info','price_anomaly')),
  confidence NUMERIC,
  rationale TEXT,
  model_used TEXT NOT NULL,      -- e.g. 'ollama:qwen3:14b' or 'claude:claude-haiku-4-5'
  raw_llm_response JSONB,
  created_at TIMESTAMPTZ DEFAULT now()
)
```

## Score sign convention

Every `*_score` column above is 0-1, where **1.0 always means "better"/more desirable** —
e.g. `noise_score` means quietness, not raw noise level, and `parking_ease_score` means
easy-to-park, not restriction density. This is what keeps composite scoring
(`app/services/scoring.py`) a plain weighted average with no per-factor sign-flipping
scattered through the code. Applies to `neighborhood_factors.score`,
`neighborhood_commute_times.transit_score`, every `neighborhood_scores.*_score` column, and
every `listing_scores.*_score` column.

## Indexes

Added in migration 0001:

- `listings(neighborhood_id)`
- `listing_price_history(listing_id, observed_at)`
- `pipeline_run_events(run_id, level)`
- `audit_flags(listing_id)`

Migration 0002 added no further standalone indexes — every new table's `UNIQUE` constraint
(e.g. `neighborhood_factors(neighborhood_id, run_id, factor_type)`) already creates a
supporting index for the lookups those tables are queried by today. Revisit once real query
patterns (e.g. the eventual live site's read paths) are known, same as this section's
original note said for migration 0001's four.
