"""Tier-3 local-phase job: reads the neighborhood_factors/commute/parking
snapshots written by load_safety_and_noise.py, load_parking.py, and
load_transit_connectivity.py, and combines them into one composite score per
neighborhood via app/services/scoring.py. Writes the "current" rollup to
data/processed/neighborhood_scores.parquet (layer='processed' — overwritten
each run, not timestamped, since it's a derived rollup, not a captured
snapshot).

walkability, transit_proximity, tree_canopy, and grocery_access have no job
populating them this phase (see docs/local-data-phase.md) — their
NeighborhoodFactors fields stay at the None default for every neighborhood.
compute_neighborhood_composite_score already handles that gracefully
(excluded from the weighted average, noted rather than crashing).
"""

import json
import logging
from typing import Any, TypedDict

from app.jobs.records import load_neighborhood_geopoints
from app.local_pipeline import (
    log_event,
    read_latest_snapshot,
    stage,
    start_local_run,
    write_snapshot,
)
from app.services.geo import GeoPoint, PointId
from app.services.scoring import (
    CommuteInfo,
    NeighborhoodFactors,
    ScoreWeights,
    compute_neighborhood_composite_score,
)

logger = logging.getLogger(__name__)

# compute_neighborhood_composite_score never reads NeighborhoodFactors's own
# neighborhood_id field, only its *_score fields -- real neighborhood
# identity during this local phase is the *name* (see records.py), carried
# separately as this function's dict keys and the output row's
# neighborhood_id. NeighborhoodFactors.neighborhood_id stays a strict `int`
# (it's Postgres-shaped, unlike the local-phase row types in records.py), so
# this placeholder keeps that dataclass untouched rather than loosening its
# typing just for this one caller.
_UNUSED_NEIGHBORHOOD_ID = 0


class NeighborhoodScoreRow(TypedDict):
    neighborhood_id: PointId
    score: float | None
    components: str  # JSON-encoded dict[str, float | None]
    notes: str  # JSON-encoded list[str]


def _build_factors(
    neighborhood_id: PointId,
    safety_by_neighborhood: dict[PointId, float | None],
    noise_by_neighborhood: dict[PointId, float | None],
    transit_by_neighborhood: dict[PointId, float | None],
    parking_by_neighborhood: dict[PointId, float | None],
) -> NeighborhoodFactors:
    return NeighborhoodFactors(
        neighborhood_id=_UNUSED_NEIGHBORHOOD_ID,
        transit_connectivity_score=transit_by_neighborhood.get(neighborhood_id),
        safety_score=safety_by_neighborhood.get(neighborhood_id),
        noise_score=noise_by_neighborhood.get(neighborhood_id),
        parking_ease_score=parking_by_neighborhood.get(neighborhood_id),
    )


def compute_neighborhood_scores(
    safety_rows: list[dict[str, Any]],
    noise_rows: list[dict[str, Any]],
    transit_rows: list[dict[str, Any]],
    parking_rows: list[dict[str, Any]],
    commute_rows: list[dict[str, Any]],
    neighborhoods: list[GeoPoint],
    weights: ScoreWeights | None = None,
) -> list[NeighborhoodScoreRow]:
    weights = weights or ScoreWeights()

    safety_by_neighborhood: dict[PointId, float | None] = {
        r["neighborhood_id"]: r["score"] for r in safety_rows
    }
    noise_by_neighborhood: dict[PointId, float | None] = {
        r["neighborhood_id"]: r["score"] for r in noise_rows
    }
    transit_by_neighborhood: dict[PointId, float | None] = {
        r["neighborhood_id"]: r["score"] for r in transit_rows
    }
    parking_by_neighborhood: dict[PointId, float | None] = {
        r["neighborhood_id"]: r["parking_ease_score"] for r in parking_rows
    }

    commutes_by_neighborhood: dict[PointId, list[CommuteInfo]] = {n.id: [] for n in neighborhoods}
    for row in commute_rows:
        neighborhood_id = row["neighborhood_id"]
        if neighborhood_id not in commutes_by_neighborhood:
            continue
        commutes_by_neighborhood[neighborhood_id].append(
            CommuteInfo(
                job_hub_name=row["job_hub_name"],
                commute_minutes=row["commute_minutes"],
                transit_score=row["transit_score"],
            )
        )

    rows: list[NeighborhoodScoreRow] = []
    for neighborhood in neighborhoods:
        factors = _build_factors(
            neighborhood.id,
            safety_by_neighborhood,
            noise_by_neighborhood,
            transit_by_neighborhood,
            parking_by_neighborhood,
        )
        result = compute_neighborhood_composite_score(
            factors, commutes_by_neighborhood.get(neighborhood.id, []), weights
        )
        rows.append(
            NeighborhoodScoreRow(
                neighborhood_id=neighborhood.id,
                score=result.score,
                components=json.dumps(result.components),
                notes=json.dumps(result.notes),
            )
        )
    return rows


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    run = start_local_run()
    neighborhoods = load_neighborhood_geopoints()

    with stage(run, "compute_local_neighborhood_scores"):
        safety_rows = read_latest_snapshot("neighborhood_factors_safety")
        noise_rows = read_latest_snapshot("neighborhood_factors_noise")
        transit_rows = read_latest_snapshot("neighborhood_factors_transit_connectivity")
        parking_rows = read_latest_snapshot("neighborhood_parking_ease")
        commute_rows = read_latest_snapshot("neighborhood_commute_times")

        rows = compute_neighborhood_scores(
            safety_rows, noise_rows, transit_rows, parking_rows, commute_rows, neighborhoods
        )
        write_snapshot("neighborhood_scores", [dict(r) for r in rows], layer="processed")

        summary = (
            f"{len(rows)} neighborhoods scored from {len(safety_rows)} safety, "
            f"{len(noise_rows)} noise, {len(transit_rows)} transit, "
            f"{len(parking_rows)} parking, {len(commute_rows)} commute rows"
        )
        log_event(run, "compute_local_neighborhood_scores", "info", summary)


if __name__ == "__main__":
    main()
