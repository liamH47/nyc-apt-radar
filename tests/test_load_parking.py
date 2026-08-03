import json
from pathlib import Path
from typing import Any

import httpx
import respx

from app.clients.nyc_open_data import NYC_OPEN_DATA_BASE_URL
from app.jobs.load_parking import (
    PARKING_METERS_DATASET_ID,
    PARKING_REGULATIONS_DATASET_ID,
    compute_parking_factor,
    fetch_parking_meters,
    fetch_parking_regulations,
)
from app.services.geo import GeoPoint

FIXTURES_DIR = Path(__file__).parent / "fixtures" / "nyc_open_data"

# Real coordinates from the parking_regulations fixture: Liberty Ave & 111 St,
# Queens converts to roughly (40.685, -73.831) — see tests/test_geo.py.
QUEENS_NEIGHBORHOOD = GeoPoint(id="Astoria", lat=40.685, lon=-73.831)
FAR_NEIGHBORHOOD = GeoPoint(id="Inwood", lat=40.8677, lon=-73.9212)


def _load_fixture(name: str) -> list[dict[str, Any]]:
    data: list[dict[str, Any]] = json.loads((FIXTURES_DIR / f"{name}.json").read_text())
    return data


@respx.mock
def test_fetch_parking_regulations_returns_real_fixture_shape() -> None:
    respx.get(f"{NYC_OPEN_DATA_BASE_URL}/{PARKING_REGULATIONS_DATASET_ID}.json").mock(
        return_value=httpx.Response(200, json=_load_fixture("parking_regulations"))
    )

    rows = fetch_parking_regulations()

    assert rows
    assert "sign_x_coord" in rows[0]
    assert "sign_y_coord" in rows[0]


@respx.mock
def test_fetch_parking_meters_returns_real_fixture_shape() -> None:
    respx.get(f"{NYC_OPEN_DATA_BASE_URL}/{PARKING_METERS_DATASET_ID}.json").mock(
        return_value=httpx.Response(200, json=_load_fixture("parking_meters"))
    )

    rows = fetch_parking_meters()

    assert rows
    assert "lat" in rows[0]
    assert "long" in rows[0]


def test_compute_parking_factor_converts_state_plane_and_buckets_by_proximity() -> None:
    # The exact real row from the captured fixture (see docstring above).
    signs = [{"order_number": "P-01863203", "sign_x_coord": "1031236", "sign_y_coord": "188870"}]

    rows = compute_parking_factor(signs, [], [QUEENS_NEIGHBORHOOD, FAR_NEIGHBORHOOD])
    by_neighborhood = {r["neighborhood_id"]: r for r in rows}

    assert by_neighborhood["Astoria"]["regulation_sign_count"] == 1.0
    assert by_neighborhood["Inwood"]["regulation_sign_count"] == 0.0
    # More restriction signage nearby -> lower (harder) parking ease score.
    assert by_neighborhood["Astoria"]["parking_ease_score"] == 0.0
    assert by_neighborhood["Inwood"]["parking_ease_score"] == 1.0


def test_compute_parking_factor_captures_meter_count_without_scoring_it() -> None:
    meters = [{"meter_number": "1", "lat": "40.685", "long": "-73.831"}]

    rows = compute_parking_factor([], meters, [QUEENS_NEIGHBORHOOD])

    assert rows[0]["meter_count"] == 1.0
    # No regulation signs at all -> min_max_scale sees a single (0.0) value
    # for every neighborhood -> neutral 0.5, not skewed by meter presence.
    assert rows[0]["parking_ease_score"] == 0.5


def test_compute_parking_factor_skips_rows_missing_coordinates() -> None:
    signs: list[dict[str, Any]] = [
        {"order_number": "1", "sign_x_coord": "1031236", "sign_y_coord": "188870"},
        {"order_number": "2", "sign_x_coord": None, "sign_y_coord": None},
    ]
    rows = compute_parking_factor(signs, [], [QUEENS_NEIGHBORHOOD])
    assert rows[0]["regulation_sign_count"] == 1.0


def test_compute_parking_factor_skips_malformed_coordinates() -> None:
    signs = [{"order_number": "1", "sign_x_coord": "not-a-number", "sign_y_coord": "188870"}]
    rows = compute_parking_factor(signs, [], [QUEENS_NEIGHBORHOOD])
    assert rows[0]["regulation_sign_count"] == 0.0


def test_compute_parking_factor_meters_skip_missing_and_malformed_coordinates() -> None:
    meters: list[dict[str, Any]] = [
        {"meter_number": "1", "lat": "40.685", "long": "-73.831"},
        {"meter_number": "2", "lat": None, "long": None},
        {"meter_number": "3", "lat": "not-a-number", "long": "-73.831"},
    ]
    rows = compute_parking_factor([], meters, [QUEENS_NEIGHBORHOOD])
    assert rows[0]["meter_count"] == 1.0


def test_compute_parking_factor_ignores_points_outside_range_of_every_neighborhood() -> None:
    # Somewhere in the Atlantic — outside MAX_ASSIGNMENT_KM of any tracked
    # neighborhood, so both signs and meters here must be dropped rather
    # than miscounted or crashing on a missing dict key.
    far_meters = [{"meter_number": "1", "lat": "35.0", "long": "-40.0"}]
    rows = compute_parking_factor([], far_meters, [QUEENS_NEIGHBORHOOD])
    assert rows[0]["meter_count"] == 0.0
