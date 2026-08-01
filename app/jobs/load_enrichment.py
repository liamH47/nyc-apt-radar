"""Tier-3 ingestion: public enrichment data (MTA GTFS subway stops, NYC Open
Data DOT parking regulations) used to compute per-neighborhood
transit-proximity and parking-ease scores. Scheduled weekly, not nightly
(see infra/ofelia/config.ini) — this data barely changes day to day.
"""

import csv
import io
import logging
import math
import zipfile
from typing import Any

import httpx

from app.db.models import (
    Neighborhood,
    NeighborhoodScore,
    ParkingRegulation,
    TransitStation,
)
from app.db.session import get_session
from app.metrics import push_job_metrics
from app.pipeline_run import get_or_create_run, log_event, stage

logger = logging.getLogger(__name__)

MTA_GTFS_URL = "http://web.mta.info/developers/data/nyct/subway/google_transit.zip"

# NYC Open Data (Socrata) dataset for DOT parking regulations. Verify the
# actual dataset ID against data.cityofnewyork.us before relying on this in
# production — left as a clearly-flagged placeholder rather than a guessed ID.
NYC_OPEN_DATA_PARKING_DATASET_URL = (
    "https://data.cityofnewyork.us/resource/REPLACE_WITH_VERIFIED_DATASET_ID.json"
)


def load_transit_stations(session: Any) -> int:
    existing = session.query(TransitStation).count()
    if existing > 0:
        logger.info("transit_stations already loaded (%d rows), skipping refetch", existing)
        return 0

    response = httpx.get(MTA_GTFS_URL, timeout=30.0, follow_redirects=True)
    response.raise_for_status()

    loaded = 0
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive, archive.open("stops.txt") as fh:
        reader = csv.DictReader(io.TextIOWrapper(fh, encoding="utf-8-sig"))
        for row in reader:
            if not row.get("stop_lat") or not row.get("stop_lon"):
                continue
            session.add(
                TransitStation(
                    gtfs_stop_id=row["stop_id"],
                    name=row["stop_name"],
                    lat=float(row["stop_lat"]),
                    lon=float(row["stop_lon"]),
                )
            )
            loaded += 1
    return loaded


def load_parking_regulations(session: Any) -> int:
    try:
        response = httpx.get(
            NYC_OPEN_DATA_PARKING_DATASET_URL, params={"$limit": 5000}, timeout=30.0
        )
        response.raise_for_status()
    except httpx.HTTPError:
        logger.warning("NYC Open Data parking dataset unreachable (placeholder URL?), skipping")
        return 0

    rows = response.json()
    for row in rows:
        session.add(
            ParkingRegulation(
                source_dataset="nyc_open_data_dot_parking",
                regulation_type=row.get("sign_description"),
                raw=row,
            )
        )
    return len(rows)


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def compute_neighborhood_scores(session: Any, run_id: str) -> int:
    stations = session.query(TransitStation).all()
    neighborhoods = session.query(Neighborhood).all()
    computed = 0

    for neighborhood in neighborhoods:
        transit_score = None
        has_lat = neighborhood.centroid_lat is not None
        has_lon = neighborhood.centroid_lon is not None
        if has_lat and has_lon and stations:
            nearest_km = min(
                _haversine_km(
                    float(neighborhood.centroid_lat),
                    float(neighborhood.centroid_lon),
                    float(s.lat),
                    float(s.lon),
                )
                for s in stations
            )
            # 0km -> 1.0, 2km+ -> 0.0, linear in between
            transit_score = max(0.0, 1.0 - nearest_km / 2.0)

        regulation_count = (
            session.query(ParkingRegulation)
            .filter(ParkingRegulation.neighborhood_id == neighborhood.id)
            .count()
        )
        # More regulation rows nearby -> harder to park. Capped, not calibrated
        # against real data yet (see NYC_OPEN_DATA_PARKING_DATASET_URL note above).
        parking_score = max(0.0, 1.0 - regulation_count / 50.0) if regulation_count else None

        session.add(
            NeighborhoodScore(
                neighborhood_id=neighborhood.id,
                run_id=run_id,
                transit_proximity_score=transit_score,
                parking_ease_score=parking_score,
            )
        )
        computed += 1
    return computed


def main() -> None:
    logging.basicConfig(level=logging.INFO)

    with get_session() as session:
        run = get_or_create_run(session)

        with stage(session, run, "load_enrichment"):
            stations_loaded = load_transit_stations(session)
            regulations_loaded = load_parking_regulations(session)
            if regulations_loaded == 0:
                log_event(
                    session,
                    run,
                    "load_enrichment",
                    "warn",
                    "parking regulations dataset URL is a placeholder — no data loaded",
                )
            session.flush()
            scores_computed = compute_neighborhood_scores(session, str(run.id))
            run.records_enriched = stations_loaded + regulations_loaded + scores_computed

    push_job_metrics("load_enrichment")


if __name__ == "__main__":
    main()
