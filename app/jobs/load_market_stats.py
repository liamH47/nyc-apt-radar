"""Tier-3/Tier-B local-phase job: RentCast /markets rent + listing-velocity
stats, segmented by bedroom count, feeding rent_benchmarks and
neighborhood_market_stats. Gated on settings.rentcast_api_key being present
-- logs a warning and returns rather than crashing when it isn't (same
graceful-degradation pattern as app/jobs/load_enrichment.py's placeholder
URL handling).

No RentCast API key has been available to test this against yet (see
docs/data-sourcing-and-ethics.md) -- built and tested against a hand-built
fixture matching RentCast's published response schema
(developers.rentcast.io/reference/market-statistics), not a real captured
response. Re-validate with scripts/refresh_fixtures.py-style real capture
the moment a key exists.
"""

import logging
from collections.abc import Iterator
from typing import Any

from app.clients.rentcast import RentCastClient
from app.config import settings
from app.jobs.records import (
    NeighborhoodMarketStatsRow,
    RentBenchmarkRow,
    load_neighborhood_zip_codes,
)
from app.local_pipeline import log_event, stage, start_local_run, write_snapshot
from app.services.geo import PointId
from app.services.scoring import BedroomType

logger = logging.getLogger(__name__)

MARKET_STATS_SOURCE = "rentcast_markets"

_BEDROOM_COUNT_TO_TYPE: dict[int, BedroomType] = {
    0: "studio",
    1: "1br",
    2: "2br",
    3: "3br",
    4: "4br",
    5: "5br",
}


def _bedroom_count_to_type(bedrooms: int) -> BedroomType | None:
    if bedrooms >= 6:
        return "6br_plus"
    return _BEDROOM_COUNT_TO_TYPE.get(bedrooms)


def fetch_all_market_stats(
    neighborhood_zip_codes: dict[str, list[str]], rentcast: RentCastClient
) -> dict[PointId, dict[str, Any]]:
    """One /markets call per neighborhood, using its first tracked zip code.
    Neighborhoods with no zip_codes entry in neighborhoods.yaml are skipped,
    not guessed at."""
    results: dict[PointId, dict[str, Any]] = {}
    for neighborhood_name, zip_codes in neighborhood_zip_codes.items():
        if not zip_codes:
            continue
        results[neighborhood_name] = rentcast.fetch_market_stats(zip_codes[0])
    return results


def _iter_bedroom_entries(
    market_stats_by_neighborhood: dict[PointId, dict[str, Any]],
) -> Iterator[tuple[PointId, BedroomType, dict[str, Any], str | None]]:
    for neighborhood_id, payload in market_stats_by_neighborhood.items():
        rental_data = payload.get("rentalData") or {}
        period = rental_data.get("lastUpdatedDate")
        for entry in rental_data.get("dataByBedrooms", []):
            bedroom_type = _bedroom_count_to_type(entry.get("bedrooms", -1))
            if bedroom_type is None:
                continue
            yield neighborhood_id, bedroom_type, entry, period


def _to_cents(dollars: float | None) -> int | None:
    return round(dollars * 100) if dollars is not None else None


def compute_rent_benchmark_rows(
    market_stats_by_neighborhood: dict[PointId, dict[str, Any]],
) -> list[RentBenchmarkRow]:
    return [
        RentBenchmarkRow(
            neighborhood_id=neighborhood_id,
            bedroom_type=bedroom_type,
            source=MARKET_STATS_SOURCE,
            median_rent_cents=_to_cents(entry.get("medianRent")),
            average_rent_cents=_to_cents(entry.get("averageRent")),
            sample_size=entry.get("totalListings"),
            period=period,
        )
        for neighborhood_id, bedroom_type, entry, period in _iter_bedroom_entries(
            market_stats_by_neighborhood
        )
    ]


def compute_neighborhood_market_stats_rows(
    market_stats_by_neighborhood: dict[PointId, dict[str, Any]],
) -> list[NeighborhoodMarketStatsRow]:
    return [
        NeighborhoodMarketStatsRow(
            neighborhood_id=neighborhood_id,
            bedroom_type=bedroom_type,
            source=MARKET_STATS_SOURCE,
            median_days_on_market=entry.get("medianDaysOnMarket"),
            average_days_on_market=entry.get("averageDaysOnMarket"),
            new_listings_count=entry.get("newListings"),
            total_listings_count=entry.get("totalListings"),
            median_rent_cents=_to_cents(entry.get("medianRent")),
            average_rent_cents=_to_cents(entry.get("averageRent")),
            period=period,
        )
        for neighborhood_id, bedroom_type, entry, period in _iter_bedroom_entries(
            market_stats_by_neighborhood
        )
    ]


def main() -> None:
    logging.basicConfig(level=logging.INFO)

    if not settings.rentcast_api_key:
        logger.warning("RENTCAST_API_KEY not set, skipping load_market_stats")
        return

    run = start_local_run()
    neighborhood_zip_codes = load_neighborhood_zip_codes()

    with stage(run, "load_market_stats"):
        with RentCastClient() as rentcast:
            market_stats_by_neighborhood = fetch_all_market_stats(neighborhood_zip_codes, rentcast)

        benchmark_rows = compute_rent_benchmark_rows(market_stats_by_neighborhood)
        stats_rows = compute_neighborhood_market_stats_rows(market_stats_by_neighborhood)

        write_snapshot("rent_benchmarks", [dict(r) for r in benchmark_rows], run=run)
        write_snapshot("neighborhood_market_stats", [dict(r) for r in stats_rows], run=run)

        summary = (
            f"{len(market_stats_by_neighborhood)} neighborhoods queried -> "
            f"{len(benchmark_rows)} rent benchmarks, {len(stats_rows)} market stats rows"
        )
        log_event(run, "load_market_stats", "info", summary)


if __name__ == "__main__":
    main()
