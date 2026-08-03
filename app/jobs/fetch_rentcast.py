"""Tier-1 ingestion: pull NYC rental listings from the RentCast free tier
(50 calls/month, see docs/data-sourcing-and-ethics.md for the combined
cadence budget) and push them onto the `listings.raw` Redis stream for the
processor to validate and upsert.

Two cadences, both driven by infra/ofelia/config.ini (not branching in this
file): "zip_targeted" (the 6 explicitly tracked zips, every 3rd night) and
"citywide" (breadth supplement via RentCastClient.fetch_citywide, weekly).
"""

import logging
import sys
from typing import Any, Literal

import redis

from app.clients.rentcast import RentCastClient
from app.config import settings
from app.db.session import get_session
from app.metrics import LISTINGS_FETCHED_TOTAL, push_job_metrics
from app.pipeline_run import get_or_create_run, stage
from app.schemas.listing import ListingIn
from app.streams import LISTINGS_RAW_STREAM, produce

logger = logging.getLogger(__name__)


def _to_listing_in(raw: dict[str, Any], run_id: str) -> ListingIn:
    return ListingIn(
        run_id=run_id,
        external_id=str(raw.get("id") or raw.get("formattedAddress") or raw["addressLine1"]),
        source="rentcast",
        borough=None,
        neighborhood_name=raw.get("city"),
        address=raw.get("formattedAddress") or raw.get("addressLine1"),
        lat=raw.get("latitude"),
        lon=raw.get("longitude"),
        bedrooms=raw.get("bedrooms"),
        bathrooms=raw.get("bathrooms"),
        sqft=raw.get("squareFootage"),
        price_cents=int(raw["price"] * 100) if raw.get("price") is not None else None,
        listing_url=raw.get("listingUrl"),
        is_active=raw.get("status", "Active") == "Active",
        raw_payload=raw,
    )


def main(mode: Literal["zip_targeted", "citywide"] = "zip_targeted") -> None:
    logging.basicConfig(level=logging.INFO)
    redis_client = redis.Redis.from_url(settings.redis_url)

    with get_session() as session:
        run = get_or_create_run(session)
        run_id = str(run.id)

        with stage(session, run, "fetch_rentcast"):
            with RentCastClient() as rentcast:
                raw_listings = (
                    rentcast.fetch_citywide()
                    if mode == "citywide"
                    else rentcast.fetch_rental_listings()
                )

            fetched = 0
            for raw in raw_listings:
                try:
                    listing = _to_listing_in(raw, run_id)
                except Exception:
                    logger.exception("skipping malformed RentCast record")
                    LISTINGS_FETCHED_TOTAL.labels(source="rentcast", status="error").inc()
                    continue
                produce(redis_client, LISTINGS_RAW_STREAM, listing.model_dump(mode="json"))
                LISTINGS_FETCHED_TOTAL.labels(source="rentcast", status="ok").inc()
                fetched += 1

            run.records_fetched_rentcast = fetched

    push_job_metrics("fetch_rentcast")


if __name__ == "__main__":
    main("citywide" if "citywide" in sys.argv[1:] else "zip_targeted")
