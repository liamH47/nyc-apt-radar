"""Shared row shapes the load_*.py jobs write via app/local_pipeline.py and
app/jobs/compute_local_neighborhood_scores.py reads back. Mirrors the
neighborhood_factors / neighborhood_commute_times tables in migration 0002 —
see docs/schema.md — so porting to real Postgres writes later is a
straightforward mapping, not a redesign.
"""

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Literal, TypedDict

import yaml

from app.services.geo import GeoPoint
from app.services.scoring import BedroomType

NEIGHBORHOODS_YAML_PATH = (
    Path(__file__).resolve().parent.parent.parent / "db" / "seed" / "neighborhoods.yaml"
)
JOB_HUBS_YAML_PATH = Path(__file__).resolve().parent.parent.parent / "db" / "seed" / "job_hubs.yaml"

FactorType = Literal[
    "walkability", "transit_connectivity", "safety", "noise", "tree_canopy", "grocery_access"
]
CommuteMethod = Literal["gtfs_proxy", "google_routes"]


@dataclass(frozen=True)
class NeighborhoodFactorRow:
    # int once backfilled into Postgres; str (neighborhood name) during this
    # local-only phase, matching load_neighborhood_geopoints's GeoPoint.id.
    neighborhood_id: int | str
    factor_type: FactorType
    score: float | None
    raw_value: float | None
    raw_unit: str
    source_dataset: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def load_neighborhood_geopoints(yaml_path: Path = NEIGHBORHOODS_YAML_PATH) -> list[GeoPoint]:
    """Neighborhood centroids as GeoPoints, keyed by neighborhood *name* (not
    a numeric id — this phase has no live Postgres to assign one; the
    eventual backfill resolves name -> real neighborhood_id via the
    UNIQUE(borough, name) constraint). Skips any row missing a centroid."""
    rows: list[dict[str, Any]] = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
    return [
        GeoPoint(id=row["name"], lat=row["centroid_lat"], lon=row["centroid_lon"])
        for row in rows
        if row.get("centroid_lat") is not None and row.get("centroid_lon") is not None
    ]


def load_job_hub_geopoints(yaml_path: Path = JOB_HUBS_YAML_PATH) -> list[GeoPoint]:
    """Job hub locations as GeoPoints, keyed by hub *name* — same
    name-as-id transitional convention as load_neighborhood_geopoints."""
    rows: list[dict[str, Any]] = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
    return [GeoPoint(id=row["name"], lat=row["lat"], lon=row["lon"]) for row in rows]


def load_neighborhood_zip_codes(
    yaml_path: Path = NEIGHBORHOODS_YAML_PATH,
) -> dict[str, list[str]]:
    """Neighborhood name -> its tracked zip codes, for jobs that query a
    per-zip API (e.g. RentCast) rather than doing geo-bucketing. Skips any
    row missing zip_codes entirely — same "don't invent data" stance as
    load_neighborhood_geopoints's centroid skip."""
    rows: list[dict[str, Any]] = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
    return {row["name"]: row["zip_codes"] for row in rows if row.get("zip_codes")}


@dataclass(frozen=True)
class NeighborhoodCommuteRow:
    neighborhood_id: int | str  # see NeighborhoodFactorRow's comment
    job_hub_name: str
    method: CommuteMethod
    transit_score: float | None
    commute_minutes: float | None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class NeighborhoodParkingRow(TypedDict):
    """Feeds the pre-existing neighborhood_scores.parking_ease_score column
    directly — NOT the new neighborhood_factors table, since that column
    already existed before this session's work and 'parking_ease' is
    deliberately not one of neighborhood_factors' CHECK-constrained
    factor_type values (see docs/schema.md)."""

    neighborhood_id: int | str
    parking_ease_score: float | None
    regulation_sign_count: float
    meter_count: float


class RentBenchmarkRow(TypedDict):
    """Mirrors the rent_benchmarks table. sample_size is RentCast's
    totalListings for that bedroom_type/zip -- how many listings the
    median/average were computed over, not a separate count."""

    neighborhood_id: int | str
    bedroom_type: BedroomType
    source: str
    median_rent_cents: int | None
    average_rent_cents: int | None
    sample_size: int | None
    period: str | None


class NeighborhoodMarketStatsRow(TypedDict):
    """Mirrors the neighborhood_market_stats table -- the listing-velocity
    half of a RentCast /markets response (median_rent_cents/average_rent_cents
    are duplicated from RentBenchmarkRow here too, since both tables carry
    them independently per migration 0002)."""

    neighborhood_id: int | str
    bedroom_type: BedroomType
    source: str
    median_days_on_market: float | None
    average_days_on_market: float | None
    new_listings_count: int | None
    total_listings_count: int | None
    median_rent_cents: int | None
    average_rent_cents: int | None
    period: str | None
