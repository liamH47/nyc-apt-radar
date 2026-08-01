# Data sourcing policy

This is the one part of the stack with real ToS/legal exposure. Read this before touching
`app/jobs/fetch_rentcast.py` or `app/jobs/scrape_aggregates.py`.

## Tier 1 — RentCast API (primary)

[RentCast](https://rentcast.io) free "Developer" tier: **50 API calls/month**. This is the
binding constraint, not NYC coverage (RentCast covers NYC zip-level rental listings).

- Call **at most once per night** — one call covering target NYC zip codes via the rental
  listings search endpoint (up to ~500 results/call). ~14 calls for the full vacation window,
  leaving headroom for build-day testing.
- All dev/test iteration uses **recorded VCR cassettes** (`vcrpy`) of real responses, captured
  once. Never burn real quota outside the actual nightly scheduled job.
- **If NYC coverage proves insufficient on the free tier**: do not chase a second vendor
  mid-build. Re-weight toward tiers 2 and 3 as primary sources, keep RentCast for whatever
  partial coverage it has, and note the substitution here with a date.

## Tier 2 — Low-risk aggregate scraping (secondary)

Scope is strictly **neighborhood-level aggregate counts and median price**, e.g. "1BR in
Astoria: 47 results, median $2,450." **Never full listing-detail scraping.**

Mandatory rules, enforced in `app/jobs/scrape_aggregates.py`:

1. Check `robots.txt` for the target host before every run; skip that source entirely for the
   night if disallowed.
2. Rate limit to **one request per neighborhood per night**, with a randomized delay between
   requests, and a realistic, honest `User-Agent`.
3. **Circuit breaker, not crash.** On 403 / 429 / CAPTCHA / timeout: log a `pipeline_run_events`
   row, increment `apartment_scrape_blocked_total{source=...}`, set
   `neighborhood_scrape_snapshots.was_blocked = true`, and move on to the next source/neighborhood.
   The pipeline must never fail because a scraper got blocked — this is covered by an explicit
   test (`tests/test_scrapers.py::test_blocked_scrape_does_not_crash_pipeline`).

## Tier 3 — Public enrichment data (tertiary)

- **NYC Open Data** (Socrata API) — DOT parking-regulation datasets, no auth required for
  reasonable volume. Feeds `parking_ease_score`.
- **MTA GTFS static feed** (`stops.txt`) — public, no auth. Feeds `transit_proximity_score`.
  Refreshed weekly, not nightly (station locations don't change often).

## What this project deliberately does NOT do

- No scraping of individual listing detail pages, photos, or contact info from any source.
- No bypassing CAPTCHAs, rotating proxies to evade blocks, or otherwise working around a site's
  anti-bot measures. A block is treated as a signal to back off, not an obstacle to route around.
- No synthesizing fake listings into the live dataset if a source fails — see
  `docs/architecture.md`'s note on the "no mock-data fallback in production" decision.
