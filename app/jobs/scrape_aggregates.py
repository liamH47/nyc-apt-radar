"""Tier-2 ingestion: neighborhood-level AGGREGATE counts/median price only —
never full listing scraping. See docs/data-sourcing-and-ethics.md for the
mandatory rules this module implements: robots.txt check, one request per
neighborhood per night, and a circuit breaker (never crash the pipeline).
"""

import logging
import random
import time
import urllib.robotparser
from typing import NamedTuple
from urllib.parse import urljoin

import httpx

from app.db.models import Neighborhood, NeighborhoodScrapeSnapshot
from app.db.session import get_session
from app.metrics import SCRAPE_BLOCKED_TOTAL, push_job_metrics
from app.pipeline_run import get_or_create_run, log_event, stage

logger = logging.getLogger(__name__)

# Source: (name, base_url, search_path_template taking a neighborhood name).
# These are placeholders — verify each site's actual search-results URL shape
# and robots.txt before enabling in production.
SOURCES: list[tuple[str, str]] = [
    ("craigslist_agg", "https://newyork.craigslist.org"),
    ("streeteasy_agg", "https://streeteasy.com"),
]

MIN_DELAY_SECONDS = 2.0
MAX_DELAY_SECONDS = 6.0
USER_AGENT = "nyc-apt-radar/0.1 (personal apartment-search research project)"


class ScrapeResult(NamedTuple):
    listing_count: int | None
    median_price_cents: int | None
    was_blocked: bool


def _robots_allows(base_url: str, path: str) -> bool:
    # Fetch via httpx (not RobotFileParser.read(), which uses urllib and would
    # bypass our timeout/User-Agent config and any httpx-level test mocking)
    # and hand the raw text to the parser instead.
    try:
        response = httpx.get(
            urljoin(base_url, "/robots.txt"), headers={"User-Agent": USER_AGENT}, timeout=10.0
        )
        response.raise_for_status()
    except httpx.HTTPError:
        logger.warning("could not fetch robots.txt for %s, treating as disallowed", base_url)
        return False

    parser = urllib.robotparser.RobotFileParser()
    parser.parse(response.text.splitlines())
    return parser.can_fetch(USER_AGENT, urljoin(base_url, path))


def scrape_one(base_url: str, neighborhood: str) -> ScrapeResult:
    """Placeholder aggregate-count scraper. Real selectors are source-specific
    and deliberately not hardcoded here — wire up the actual search-results
    parsing before relying on this for real data, keeping the same
    robots.txt-check / circuit-breaker contract."""
    search_path = f"/search/{neighborhood.lower().replace(' ', '-')}"
    if not _robots_allows(base_url, search_path):
        return ScrapeResult(None, None, was_blocked=True)

    try:
        response = httpx.get(
            urljoin(base_url, search_path),
            headers={"User-Agent": USER_AGENT},
            timeout=10.0,
            follow_redirects=True,
        )
        if response.status_code in (403, 429):
            return ScrapeResult(None, None, was_blocked=True)
        response.raise_for_status()
    except httpx.HTTPError:
        return ScrapeResult(None, None, was_blocked=True)

    # TODO: parse response.text for a real listing count / median price once
    # each source's markup has been inspected. Returning "no data" rather than
    # fabricating a number until that's done.
    return ScrapeResult(None, None, was_blocked=False)


def main() -> None:
    logging.basicConfig(level=logging.INFO)

    with get_session() as session:
        run = get_or_create_run(session)
        neighborhoods = session.query(Neighborhood).all()

        with stage(session, run, "scrape_aggregates"):
            scraped = 0
            for source_name, base_url in SOURCES:
                for neighborhood in neighborhoods:
                    result = scrape_one(base_url, neighborhood.name)
                    if result.was_blocked:
                        SCRAPE_BLOCKED_TOTAL.labels(source=source_name).inc()
                        log_event(
                            session,
                            run,
                            "scrape_aggregates",
                            "warn",
                            f"{source_name} blocked for {neighborhood.name}",
                        )
                    session.add(
                        NeighborhoodScrapeSnapshot(
                            neighborhood_id=neighborhood.id,
                            run_id=run.id,
                            source=source_name,
                            listing_count=result.listing_count,
                            median_price_cents=result.median_price_cents,
                            was_blocked=result.was_blocked,
                        )
                    )
                    scraped += 1
                    time.sleep(random.uniform(MIN_DELAY_SECONDS, MAX_DELAY_SECONDS))

            run.records_scraped = scraped

    push_job_metrics("scrape_aggregates")


if __name__ == "__main__":
    main()
