import logging
import socket
import time
from typing import Any

import redis
from pydantic import ValidationError
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.config import settings
from app.db.models import Listing, ListingPriceHistory, Neighborhood
from app.db.session import get_session
from app.metrics import (
    LISTINGS_NEW_TOTAL,
    LISTINGS_UPDATED_TOTAL,
    STAGE_DURATION_SECONDS,
    start_http_server,
)
from app.schemas.listing import ListingIn
from app.streams import LISTINGS_PENDING_AUDIT_STREAM, LISTINGS_RAW_STREAM, consume, produce

logger = logging.getLogger(__name__)

CONSUMER_GROUP = "processor-group"
METRICS_PORT = 9100


def _neighborhood_id(session: Any, borough: str | None, name: str | None) -> int | None:
    if not borough or not name:
        return None
    row = session.query(Neighborhood).filter_by(borough=borough, name=name).one_or_none()
    return row.id if row else None


def handle_listing(client: redis.Redis, payload: dict[str, Any]) -> bool:
    try:
        listing = ListingIn.model_validate(payload)
    except ValidationError:
        logger.exception("invalid listing payload, dropping")
        return True  # ack — a malformed message will never become valid on retry

    start = time.monotonic()
    with get_session() as session:
        neighborhood_id = _neighborhood_id(session, listing.borough, listing.neighborhood_name)

        stmt = pg_insert(Listing).values(
            external_id=listing.external_id,
            source=listing.source,
            neighborhood_id=neighborhood_id,
            address=listing.address,
            unit=listing.unit,
            lat=listing.lat,
            lon=listing.lon,
            bedrooms=listing.bedrooms,
            bathrooms=listing.bathrooms,
            sqft=listing.sqft,
            current_price_cents=listing.price_cents,
            listing_url=listing.listing_url,
            is_active=listing.is_active,
            raw_payload=listing.raw_payload,
        )
        upsert_stmt = stmt.on_conflict_do_update(
            index_elements=["source", "external_id"],
            set_={
                "current_price_cents": stmt.excluded.current_price_cents,
                "is_active": stmt.excluded.is_active,
                "last_seen_at": stmt.excluded.last_seen_at,
                "raw_payload": stmt.excluded.raw_payload,
            },
        ).returning(Listing.id, Listing.first_seen_at, Listing.last_seen_at)
        result = session.execute(upsert_stmt).one()
        listing_id = result.id
        is_new = result.first_seen_at == result.last_seen_at

        session.add(
            ListingPriceHistory(
                listing_id=listing_id,
                run_id=listing.run_id,
                price_cents=listing.price_cents,
                is_active=listing.is_active,
            )
        )

    (LISTINGS_NEW_TOTAL if is_new else LISTINGS_UPDATED_TOTAL).labels(source=listing.source).inc()
    STAGE_DURATION_SECONDS.labels(stage="process").observe(time.monotonic() - start)

    produce(
        client,
        LISTINGS_PENDING_AUDIT_STREAM,
        {"listing_id": str(listing_id), "run_id": listing.run_id},
    )
    return True


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    start_http_server(METRICS_PORT)
    client = redis.Redis.from_url(settings.redis_url)
    consumer_name = f"processor-{socket.gethostname()}"
    consume(
        client,
        LISTINGS_RAW_STREAM,
        CONSUMER_GROUP,
        consumer_name,
        lambda payload: handle_listing(client, payload),
    )


if __name__ == "__main__":
    main()
