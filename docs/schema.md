# Schema

Managed by Alembic (`db/migrations/`). This is the reference DDL the first migration should
implement; treat this file as the source of truth if it and the migration ever drift.

```sql
-- Reference/dimension data
neighborhoods (
  id SERIAL PRIMARY KEY,
  borough TEXT NOT NULL,
  name TEXT NOT NULL,
  centroid_lat NUMERIC, centroid_lon NUMERIC,
  created_at TIMESTAMPTZ DEFAULT now(),
  UNIQUE (borough, name)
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

neighborhood_scores (           -- tier-3 derived scores, nightly
  id BIGSERIAL PRIMARY KEY,
  neighborhood_id INT REFERENCES neighborhoods(id),
  run_id UUID REFERENCES pipeline_runs(id),
  transit_proximity_score NUMERIC,
  parking_ease_score NUMERIC,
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

## Indexes (add in the second migration, once query patterns from real use are known)

- `listings(neighborhood_id)`
- `listing_price_history(listing_id, observed_at)`
- `pipeline_run_events(run_id, level)`
- `audit_flags(listing_id)`
