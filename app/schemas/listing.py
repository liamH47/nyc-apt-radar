from typing import Literal

from pydantic import BaseModel, Field

SourceName = Literal["rentcast", "craigslist_agg", "streeteasy_agg"]


class ListingIn(BaseModel):
    """A single raw listing record, as pushed onto the `listings.raw` Redis stream
    by a fetch/scrape job and consumed by the processor for validation + upsert."""

    run_id: str
    external_id: str
    source: SourceName
    neighborhood_name: str | None = None
    borough: str | None = None
    address: str | None = None
    unit: str | None = None
    lat: float | None = None
    lon: float | None = None
    bedrooms: float | None = None
    bathrooms: float | None = None
    sqft: int | None = Field(default=None, ge=0)
    price_cents: int | None = Field(default=None, ge=0)
    listing_url: str | None = None
    is_active: bool = True
    raw_payload: dict[str, object] = Field(default_factory=dict)
