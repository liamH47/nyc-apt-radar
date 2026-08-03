"""Tier-3 local-phase job: NYPD complaint data (safety) and 311 noise
complaints, bucketed to the nearest tracked neighborhood centroid. See
docs/local-data-phase.md for why this writes to local Parquet files instead
of Postgres, and docs/data-sourcing-and-ethics.md for the source policy.

Both datasets are free/no-auth NYC Open Data (Socrata), verified this
session via scripts/refresh_fixtures.py — real field names below are backed
by tests/fixtures/nyc_open_data/{nypd_complaints,complaints_311}.json, not
guessed.
"""

import logging
from typing import Any

from app.clients.nyc_open_data import fetch_dataset
from app.jobs.records import FactorType, NeighborhoodFactorRow, load_neighborhood_geopoints
from app.local_pipeline import log_event, stage, start_local_run, write_snapshot
from app.services.geo import GeoPoint, PointId, assign_to_nearest
from app.services.normalize import min_max_scale

logger = logging.getLogger(__name__)

NYPD_COMPLAINTS_DATASET_ID = "5uac-w243"
COMPLAINTS_311_DATASET_ID = "erm2-nwe9"
NOISE_COMPLAINT_TYPES = (
    "Noise - Residential",
    "Noise - Street/Sidewalk",
    "Noise - Commercial",
    "Noise - Park",
)

# How far a complaint can be from a neighborhood centroid and still count
# toward it — same nearest-centroid approximation caveat as elsewhere (see
# app/services/geo.py::assign_to_nearest).
MAX_ASSIGNMENT_KM = 1.5

# Pull the most recent slice rather than the dataset's full history (NYPD
# complaints and 311 requests each span years) — recent volume is a more
# relevant safety/noise signal than a historical total would be.
SOCRATA_PAGE_SIZE = 5000
SOCRATA_MAX_PAGES = 10


def fetch_nypd_complaints() -> list[dict[str, Any]]:
    return fetch_dataset(
        NYPD_COMPLAINTS_DATASET_ID,
        params={"$where": "latitude IS NOT NULL"},
        page_size=SOCRATA_PAGE_SIZE,
        max_pages=SOCRATA_MAX_PAGES,
    )


def fetch_noise_complaints() -> list[dict[str, Any]]:
    type_filter = " OR ".join(f"complaint_type='{t}'" for t in NOISE_COMPLAINT_TYPES)
    return fetch_dataset(
        COMPLAINTS_311_DATASET_ID,
        params={"$where": f"({type_filter}) AND latitude IS NOT NULL"},
        page_size=SOCRATA_PAGE_SIZE,
        max_pages=SOCRATA_MAX_PAGES,
    )


def _to_geopoints(records: list[dict[str, Any]], id_field: str) -> list[GeoPoint]:
    points: list[GeoPoint] = []
    for i, row in enumerate(records):
        lat, lon = row.get("latitude"), row.get("longitude")
        if lat is None or lon is None:
            continue
        try:
            points.append(GeoPoint(id=row.get(id_field, i), lat=float(lat), lon=float(lon)))
        except (TypeError, ValueError):
            continue
    return points


def compute_safety_factor(
    complaints: list[dict[str, Any]], neighborhoods: list[GeoPoint]
) -> list[NeighborhoodFactorRow]:
    points = _to_geopoints(complaints, "cmplnt_num")
    return _compute_complaint_density_factor(
        points,
        neighborhoods,
        factor_type="safety",
        raw_unit="nypd_complaints_within_1.5km",
        source_dataset=NYPD_COMPLAINTS_DATASET_ID,
    )


def compute_noise_factor(
    complaints: list[dict[str, Any]], neighborhoods: list[GeoPoint]
) -> list[NeighborhoodFactorRow]:
    points = _to_geopoints(complaints, "unique_key")
    return _compute_complaint_density_factor(
        points,
        neighborhoods,
        factor_type="noise",
        raw_unit="311_noise_complaints_within_1.5km",
        source_dataset=COMPLAINTS_311_DATASET_ID,
    )


def _compute_complaint_density_factor(
    points: list[GeoPoint],
    neighborhoods: list[GeoPoint],
    *,
    factor_type: FactorType,
    raw_unit: str,
    source_dataset: str,
) -> list[NeighborhoodFactorRow]:
    """Shared shape for both factors: count complaints assigned to each
    neighborhood, then invert-normalize (more complaints -> lower score,
    i.e. less safe / noisier) via min_max_scale(invert=True)."""
    assignment = assign_to_nearest(points, neighborhoods, max_km=MAX_ASSIGNMENT_KM)
    counts: dict[PointId, int] = dict.fromkeys((n.id for n in neighborhoods), 0)
    for neighborhood_id in assignment.values():
        if neighborhood_id is not None:
            counts[neighborhood_id] += 1

    scores = min_max_scale({k: float(v) for k, v in counts.items()}, invert=True)

    return [
        NeighborhoodFactorRow(
            neighborhood_id=neighborhood.id,
            factor_type=factor_type,
            score=scores.get(neighborhood.id),
            raw_value=float(counts.get(neighborhood.id, 0)),
            raw_unit=raw_unit,
            source_dataset=source_dataset,
        )
        for neighborhood in neighborhoods
    ]


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    run = start_local_run()
    neighborhoods = load_neighborhood_geopoints()

    with stage(run, "load_safety_and_noise"):
        nypd_complaints = fetch_nypd_complaints()
        noise_complaints = fetch_noise_complaints()

        safety_rows = compute_safety_factor(nypd_complaints, neighborhoods)
        noise_rows = compute_noise_factor(noise_complaints, neighborhoods)

        write_snapshot("neighborhood_factors_safety", [r.to_dict() for r in safety_rows], run=run)
        write_snapshot("neighborhood_factors_noise", [r.to_dict() for r in noise_rows], run=run)

        log_event(
            run,
            "load_safety_and_noise",
            "info",
            f"safety: {len(nypd_complaints)} complaints -> {len(safety_rows)} neighborhoods; "
            f"noise: {len(noise_complaints)} complaints -> {len(noise_rows)} neighborhoods",
        )


if __name__ == "__main__":
    main()
