"""Tier-3 local-phase job: MTA subway ridership + GTFS stop density,
producing a transit_connectivity factor and per-hub GTFS-proxy commute
scores. True routing-based commute times need a paid API (Google Routes)
this project doesn't have a key for yet — see docs/local-data-phase.md;
this job's per-hub numbers are a straight-line decay proxy, not real
transit directions.

The ridership dataset (5wq4-mkjj) is hosted on data.ny.gov, not
data.cityofnewyork.us like the other datasets this project uses — confirmed
this session, see app/clients/nyc_open_data.py's base_url parameter.
"""

import logging
import math
from typing import Any

from app.clients.mta_gtfs import GtfsStop, fetch_stops
from app.clients.nyc_open_data import NY_STATE_OPEN_DATA_BASE_URL, fetch_dataset
from app.jobs.records import (
    NeighborhoodCommuteRow,
    NeighborhoodFactorRow,
    load_job_hub_geopoints,
    load_neighborhood_geopoints,
)
from app.local_pipeline import log_event, stage, start_local_run, write_snapshot
from app.services.geo import GeoPoint, PointId, assign_to_nearest, haversine_km
from app.services.normalize import min_max_scale

logger = logging.getLogger(__name__)

SUBWAY_RIDERSHIP_DATASET_ID = "5wq4-mkjj"

MAX_ASSIGNMENT_KM = 1.5
# Tunable decay constant for the straight-line commute proxy: at this
# distance, a neighborhood with perfect (1.0) connectivity scores ~0.37 for
# a hub that far away. Uncalibrated against real commute times.
COMMUTE_DECAY_KM = 8.0

SOCRATA_PAGE_SIZE = 5000
# A recent slice of an hourly-granularity dataset is plenty for a relative
# cross-neighborhood signal — this isn't trying to be a ridership census.
SOCRATA_MAX_PAGES = 5


def fetch_subway_ridership() -> list[dict[str, Any]]:
    return fetch_dataset(
        SUBWAY_RIDERSHIP_DATASET_ID,
        page_size=SOCRATA_PAGE_SIZE,
        max_pages=SOCRATA_MAX_PAGES,
        base_url=NY_STATE_OPEN_DATA_BASE_URL,
    )


def _ridership_to_geopoints(records: list[dict[str, Any]]) -> list[tuple[GeoPoint, float]]:
    """One row per station x hour x fare-class, not one row per station —
    each point gets a unique id (row index, not station_complex_id) so
    multiple rows at the same station accumulate independently when bucketed
    rather than colliding in assign_to_nearest's id-keyed result."""
    points: list[tuple[GeoPoint, float]] = []
    for i, row in enumerate(records):
        lat, lon, ridership = row.get("latitude"), row.get("longitude"), row.get("ridership")
        if lat is None or lon is None or ridership is None:
            continue
        try:
            points.append((GeoPoint(id=i, lat=float(lat), lon=float(lon)), float(ridership)))
        except (TypeError, ValueError):
            continue
    return points


def compute_transit_connectivity_factor(
    stations: list[GtfsStop],
    ridership_records: list[dict[str, Any]],
    neighborhoods: list[GeoPoint],
) -> list[NeighborhoodFactorRow]:
    """Connectivity = station density blended with nearby ridership volume.
    A real GTFS-frequency-based score would need stop_times.txt
    (multi-million rows for NYC subway, out of scope this phase) — this is a
    documented substitute, not the real thing."""
    station_points = [GeoPoint(id=s.stop_id, lat=s.lat, lon=s.lon) for s in stations]
    station_assignment = assign_to_nearest(station_points, neighborhoods, max_km=MAX_ASSIGNMENT_KM)
    station_counts: dict[PointId, int] = dict.fromkeys((n.id for n in neighborhoods), 0)
    for neighborhood_id in station_assignment.values():
        if neighborhood_id is not None:
            station_counts[neighborhood_id] += 1

    ridership_points_with_values = _ridership_to_geopoints(ridership_records)
    ridership_assignment = assign_to_nearest(
        [p for p, _ in ridership_points_with_values], neighborhoods, max_km=MAX_ASSIGNMENT_KM
    )
    ridership_totals: dict[PointId, float] = dict.fromkeys((n.id for n in neighborhoods), 0.0)
    for point, value in ridership_points_with_values:
        neighborhood_id = ridership_assignment.get(point.id)
        if neighborhood_id is not None:
            ridership_totals[neighborhood_id] += value

    station_scores = min_max_scale({k: float(v) for k, v in station_counts.items()})
    ridership_scores = min_max_scale(ridership_totals)

    return [
        NeighborhoodFactorRow(
            neighborhood_id=neighborhood.id,
            factor_type="transit_connectivity",
            score=(station_scores[neighborhood.id] + ridership_scores[neighborhood.id]) / 2,
            raw_value=float(station_counts.get(neighborhood.id, 0)),
            raw_unit="gtfs_stations_within_1.5km_blended_with_ridership",
            source_dataset=f"mta_gtfs+{SUBWAY_RIDERSHIP_DATASET_ID}",
        )
        for neighborhood in neighborhoods
    ]


def compute_commute_proxy(
    connectivity_scores: dict[PointId, float],
    neighborhoods: list[GeoPoint],
    job_hubs: list[GeoPoint],
    decay_km: float = COMMUTE_DECAY_KM,
) -> list[NeighborhoodCommuteRow]:
    """transit_score = neighborhood_connectivity_score * exp(-distance_km /
    decay_km): well-connected neighborhoods that are also geographically
    closer to a given hub score higher. A straight-line proxy, not real
    transit routing."""
    rows: list[NeighborhoodCommuteRow] = []
    for neighborhood in neighborhoods:
        connectivity = connectivity_scores.get(neighborhood.id, 0.5)
        for hub in job_hubs:
            distance_km = haversine_km(neighborhood.lat, neighborhood.lon, hub.lat, hub.lon)
            rows.append(
                NeighborhoodCommuteRow(
                    neighborhood_id=neighborhood.id,
                    job_hub_name=str(hub.id),
                    method="gtfs_proxy",
                    transit_score=connectivity * math.exp(-distance_km / decay_km),
                    commute_minutes=None,  # needs Google Routes; not wired up this phase
                )
            )
    return rows


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    run = start_local_run()
    neighborhoods = load_neighborhood_geopoints()
    job_hubs = load_job_hub_geopoints()

    with stage(run, "load_transit_connectivity"):
        stations = fetch_stops()
        ridership = fetch_subway_ridership()

        factor_rows = compute_transit_connectivity_factor(stations, ridership, neighborhoods)
        write_snapshot(
            "neighborhood_factors_transit_connectivity",
            [r.to_dict() for r in factor_rows],
            run=run,
        )

        connectivity_scores = {
            r.neighborhood_id: r.score for r in factor_rows if r.score is not None
        }
        commute_rows = compute_commute_proxy(connectivity_scores, neighborhoods, job_hubs)
        write_snapshot("neighborhood_commute_times", [r.to_dict() for r in commute_rows], run=run)

        summary = (
            f"{len(stations)} stations, {len(ridership)} ridership rows -> "
            f"{len(factor_rows)} factors, {len(commute_rows)} commute rows"
        )
        log_event(run, "load_transit_connectivity", "info", summary)


if __name__ == "__main__":
    main()
