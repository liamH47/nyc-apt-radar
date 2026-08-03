"""Tier-3 local-phase job: NYC DOT parking-regulation signs and meters,
producing an improved parking_ease_score signal. Replaces the placeholder
(and single-page-only) fetch that used to live in app/jobs/load_enrichment.py
with the fully-paginated app/clients/nyc_open_data.py client.

Both dataset IDs verified this session via scripts/refresh_fixtures.py — see
tests/fixtures/nyc_open_data/{parking_regulations,parking_meters}.json.
A third candidate dataset, meter rate zones (da76-p95d), was tried and
dropped: it returned 30 real rows but every one was an empty object via the
standard Socrata JSON export (see tests/fixtures/.../parking_meter_zones.json)
— not usable without further investigation this session, not guessed at.
"""

import logging
from typing import Any

from app.clients.nyc_open_data import fetch_dataset
from app.jobs.records import NeighborhoodParkingRow, load_neighborhood_geopoints
from app.local_pipeline import log_event, stage, start_local_run, write_snapshot
from app.services.geo import GeoPoint, PointId, assign_to_nearest, state_plane_to_wgs84
from app.services.normalize import min_max_scale

logger = logging.getLogger(__name__)

PARKING_REGULATIONS_DATASET_ID = "nfid-uabd"
PARKING_METERS_DATASET_ID = "693u-uax6"

# Tighter than the complaint-density jobs' 1.5km — parking signage is
# hyper-local, and a sign 1.5km away says little about a given block.
MAX_ASSIGNMENT_KM = 1.0

# ~441K total regulation-sign rows; a meaningful slice, not the full set —
# fine for a relative density signal across 11 neighborhoods.
SOCRATA_PAGE_SIZE = 5000
SOCRATA_MAX_PAGES = 10


def fetch_parking_regulations() -> list[dict[str, Any]]:
    return fetch_dataset(
        PARKING_REGULATIONS_DATASET_ID, page_size=SOCRATA_PAGE_SIZE, max_pages=SOCRATA_MAX_PAGES
    )


def fetch_parking_meters() -> list[dict[str, Any]]:
    return fetch_dataset(
        PARKING_METERS_DATASET_ID, page_size=SOCRATA_PAGE_SIZE, max_pages=SOCRATA_MAX_PAGES
    )


def _regulation_signs_to_geopoints(records: list[dict[str, Any]]) -> list[GeoPoint]:
    """Regulation-sign rows report position as NY State Plane feet
    (sign_x_coord/sign_y_coord), not lat/lon — confirmed against a real
    captured row this session (see tests/test_geo.py's conversion test)."""
    points: list[GeoPoint] = []
    for i, row in enumerate(records):
        x, y = row.get("sign_x_coord"), row.get("sign_y_coord")
        if not x or not y:
            continue
        try:
            lat, lon = state_plane_to_wgs84(float(x), float(y))
            points.append(GeoPoint(id=row.get("order_number", i), lat=lat, lon=lon))
        except (TypeError, ValueError):
            continue
    return points


def _meters_to_geopoints(records: list[dict[str, Any]]) -> list[GeoPoint]:
    # Note the field is "long", not "lon" — confirmed against a real
    # captured row this session.
    points: list[GeoPoint] = []
    for i, row in enumerate(records):
        lat, lon = row.get("lat"), row.get("long")
        if lat is None or lon is None:
            continue
        try:
            points.append(GeoPoint(id=row.get("meter_number", i), lat=float(lat), lon=float(lon)))
        except (TypeError, ValueError):
            continue
    return points


def compute_parking_factor(
    regulation_signs: list[dict[str, Any]],
    meters: list[dict[str, Any]],
    neighborhoods: list[GeoPoint],
) -> list[NeighborhoodParkingRow]:
    """parking_ease_score is driven by regulation-sign density only (more
    restriction signage nearby -> harder to park) — same concept as the
    original load_enrichment.py computation, just fed by the fully-paginated
    dataset instead of a single 5000-row page. Meter counts are captured
    alongside as a raw signal but not yet blended into the score: there's no
    calibrated basis for whether metered (paid but guaranteed-legal) parking
    should count as easier or harder than unregulated curb space, so it's
    surfaced rather than guessed at."""
    sign_points = _regulation_signs_to_geopoints(regulation_signs)
    meter_points = _meters_to_geopoints(meters)

    sign_assignment = assign_to_nearest(sign_points, neighborhoods, max_km=MAX_ASSIGNMENT_KM)
    meter_assignment = assign_to_nearest(meter_points, neighborhoods, max_km=MAX_ASSIGNMENT_KM)

    sign_counts: dict[PointId, int] = dict.fromkeys((n.id for n in neighborhoods), 0)
    for neighborhood_id in sign_assignment.values():
        if neighborhood_id is not None:
            sign_counts[neighborhood_id] += 1

    meter_counts: dict[PointId, int] = dict.fromkeys((n.id for n in neighborhoods), 0)
    for neighborhood_id in meter_assignment.values():
        if neighborhood_id is not None:
            meter_counts[neighborhood_id] += 1

    scores = min_max_scale({k: float(v) for k, v in sign_counts.items()}, invert=True)

    return [
        NeighborhoodParkingRow(
            neighborhood_id=neighborhood.id,
            parking_ease_score=scores.get(neighborhood.id),
            regulation_sign_count=float(sign_counts.get(neighborhood.id, 0)),
            meter_count=float(meter_counts.get(neighborhood.id, 0)),
        )
        for neighborhood in neighborhoods
    ]


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    run = start_local_run()
    neighborhoods = load_neighborhood_geopoints()

    with stage(run, "load_parking"):
        regulations = fetch_parking_regulations()
        meters = fetch_parking_meters()
        rows = compute_parking_factor(regulations, meters, neighborhoods)
        write_snapshot("neighborhood_parking_ease", [dict(r) for r in rows], run=run)
        summary = f"{len(regulations)} signs, {len(meters)} meters -> {len(rows)} neighborhoods"
        log_event(run, "load_parking", "info", summary)


if __name__ == "__main__":
    main()
