import json
from pathlib import Path
from typing import Any

import httpx
import respx

from app.clients.mta_gtfs import GtfsStop
from app.clients.nyc_open_data import NY_STATE_OPEN_DATA_BASE_URL
from app.jobs.load_transit_connectivity import (
    SUBWAY_RIDERSHIP_DATASET_ID,
    _ridership_to_geopoints,
    compute_commute_proxy,
    compute_transit_connectivity_factor,
    fetch_subway_ridership,
)
from app.services.geo import GeoPoint

FIXTURES_DIR = Path(__file__).parent / "fixtures" / "nyc_open_data"

ASTORIA = GeoPoint(id="Astoria", lat=40.7643, lon=-73.9235)
FAR_NEIGHBORHOOD = GeoPoint(id="Inwood", lat=40.8677, lon=-73.9212)
JOB_HUB_NEAR = GeoPoint(id="NearHub", lat=40.7650, lon=-73.9240)
JOB_HUB_FAR = GeoPoint(id="FarHub", lat=40.9000, lon=-73.9000)


def _load_fixture(name: str) -> list[dict[str, Any]]:
    data: list[dict[str, Any]] = json.loads((FIXTURES_DIR / f"{name}.json").read_text())
    return data


@respx.mock
def test_fetch_subway_ridership_returns_real_fixture_shape() -> None:
    respx.get(f"{NY_STATE_OPEN_DATA_BASE_URL}/{SUBWAY_RIDERSHIP_DATASET_ID}.json").mock(
        return_value=httpx.Response(200, json=_load_fixture("subway_ridership"))
    )

    rows = fetch_subway_ridership()

    assert rows
    assert "latitude" in rows[0]
    assert "ridership" in rows[0]


def test_ridership_to_geopoints_assigns_unique_ids_per_row() -> None:
    # Real dataset is one row per station x hour x fare-class -- two rows at
    # the identical station/coordinates must stay distinct points so their
    # ridership values accumulate later instead of one overwriting the other.
    records = [
        {"latitude": "40.7644", "longitude": "-73.9236", "ridership": "10.0"},
        {"latitude": "40.7644", "longitude": "-73.9236", "ridership": "5.0"},
    ]

    points = _ridership_to_geopoints(records)

    assert len(points) == 2
    assert points[0][0].id != points[1][0].id
    assert {value for _, value in points} == {10.0, 5.0}


def test_ridership_to_geopoints_skips_rows_missing_fields() -> None:
    records: list[dict[str, Any]] = [
        {"latitude": "40.7644", "longitude": "-73.9236", "ridership": "10.0"},
        {"latitude": None, "longitude": None, "ridership": None},
    ]

    points = _ridership_to_geopoints(records)

    assert len(points) == 1


def test_ridership_to_geopoints_skips_malformed_values() -> None:
    records = [{"latitude": "not-a-number", "longitude": "-73.9236", "ridership": "10.0"}]

    assert _ridership_to_geopoints(records) == []


def test_compute_transit_connectivity_factor_scores_by_proximity() -> None:
    stations = [
        GtfsStop(stop_id="101", name="Near Astoria", lat=40.7644, lon=-73.9236),
        GtfsStop(stop_id="102", name="Also Near Astoria", lat=40.7645, lon=-73.9237),
    ]
    ridership = [
        {"latitude": "40.7644", "longitude": "-73.9236", "ridership": "100.0"},
    ]

    rows = compute_transit_connectivity_factor(stations, ridership, [ASTORIA, FAR_NEIGHBORHOOD])
    by_neighborhood = {r.neighborhood_id: r for r in rows}

    assert by_neighborhood["Astoria"].raw_value == 2.0
    assert by_neighborhood["Inwood"].raw_value == 0.0
    # More stations + nearby ridership -> higher (better) connectivity score.
    assert by_neighborhood["Astoria"].score == 1.0
    assert by_neighborhood["Inwood"].score == 0.0


def test_compute_transit_connectivity_factor_ridership_alone_still_differentiates() -> None:
    # Zero GTFS stations tracked at all -- ridership density should still be
    # able to push one neighborhood ahead of another on its own.
    ridership = [
        {"latitude": "40.7644", "longitude": "-73.9236", "ridership": "10.0"},
        {"latitude": "40.7645", "longitude": "-73.9237", "ridership": "5.0"},
    ]

    rows = compute_transit_connectivity_factor([], ridership, [ASTORIA, FAR_NEIGHBORHOOD])
    by_neighborhood = {r.neighborhood_id: r for r in rows}

    # Station density is tied at zero for both (blended in at 0.5/0.5), so
    # this only proves the ridership half of the blend is doing real work.
    assert by_neighborhood["Astoria"].score is not None
    assert by_neighborhood["Inwood"].score is not None
    assert by_neighborhood["Astoria"].score > by_neighborhood["Inwood"].score


def test_compute_transit_connectivity_factor_no_data_returns_neutral_scores() -> None:
    rows = compute_transit_connectivity_factor([], [], [ASTORIA, FAR_NEIGHBORHOOD])
    assert all(r.score == 0.5 for r in rows)


def test_compute_transit_connectivity_factor_ignores_out_of_range_points() -> None:
    # Somewhere in the Atlantic -- outside MAX_ASSIGNMENT_KM of any tracked
    # neighborhood, so both the station and the ridership row here must be
    # dropped rather than miscounted or crashing on a missing dict key.
    stations = [GtfsStop(stop_id="1", name="Atlantic", lat=35.0, lon=-40.0)]
    ridership = [{"latitude": "35.0", "longitude": "-40.0", "ridership": "100.0"}]

    rows = compute_transit_connectivity_factor(stations, ridership, [ASTORIA])

    assert rows[0].raw_value == 0.0
    assert rows[0].score == 0.5


def test_compute_commute_proxy_decays_with_distance() -> None:
    rows = compute_commute_proxy({"Astoria": 1.0}, [ASTORIA], [JOB_HUB_NEAR, JOB_HUB_FAR])
    by_hub = {r.job_hub_name: r for r in rows}

    near_score = by_hub["NearHub"].transit_score
    far_score = by_hub["FarHub"].transit_score
    assert near_score is not None
    assert far_score is not None
    assert near_score > far_score


def test_compute_commute_proxy_uses_neutral_connectivity_when_missing() -> None:
    rows = compute_commute_proxy({}, [ASTORIA], [JOB_HUB_NEAR])

    assert rows[0].transit_score is not None
    assert rows[0].transit_score > 0.0


def test_compute_commute_proxy_produces_one_row_per_neighborhood_hub_pair() -> None:
    rows = compute_commute_proxy(
        {"Astoria": 0.8, "Inwood": 0.2}, [ASTORIA, FAR_NEIGHBORHOOD], [JOB_HUB_NEAR, JOB_HUB_FAR]
    )

    assert len(rows) == 4
    assert all(r.method == "gtfs_proxy" for r in rows)
    assert all(r.commute_minutes is None for r in rows)
