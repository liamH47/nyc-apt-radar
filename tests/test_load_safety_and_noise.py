import json
from pathlib import Path
from typing import Any

import httpx
import respx

from app.clients.nyc_open_data import NYC_OPEN_DATA_BASE_URL
from app.jobs.load_safety_and_noise import (
    COMPLAINTS_311_DATASET_ID,
    NYPD_COMPLAINTS_DATASET_ID,
    compute_noise_factor,
    compute_safety_factor,
    fetch_noise_complaints,
    fetch_nypd_complaints,
)
from app.services.geo import GeoPoint

FIXTURES_DIR = Path(__file__).parent / "fixtures" / "nyc_open_data"

ASTORIA = GeoPoint(id="Astoria", lat=40.7643, lon=-73.9235)
FAR_NEIGHBORHOOD = GeoPoint(id="Inwood", lat=40.8677, lon=-73.9212)


def _load_fixture(name: str) -> list[dict[str, object]]:
    data: list[dict[str, object]] = json.loads((FIXTURES_DIR / f"{name}.json").read_text())
    return data


@respx.mock
def test_fetch_nypd_complaints_returns_real_fixture_shape() -> None:
    respx.get(f"{NYC_OPEN_DATA_BASE_URL}/{NYPD_COMPLAINTS_DATASET_ID}.json").mock(
        return_value=httpx.Response(200, json=_load_fixture("nypd_complaints"))
    )

    complaints = fetch_nypd_complaints()

    assert complaints
    assert "latitude" in complaints[0]
    assert "boro_nm" in complaints[0]


@respx.mock
def test_fetch_noise_complaints_returns_real_fixture_shape() -> None:
    respx.get(f"{NYC_OPEN_DATA_BASE_URL}/{COMPLAINTS_311_DATASET_ID}.json").mock(
        return_value=httpx.Response(200, json=_load_fixture("complaints_311"))
    )

    complaints = fetch_noise_complaints()

    assert complaints
    assert "complaint_type" in complaints[0]


def test_compute_safety_factor_buckets_by_proximity_and_scores_inverted() -> None:
    # Two complaints near Astoria, zero near the far neighborhood -> Astoria
    # should score *lower* (more complaints = less safe = lower score).
    complaints = [
        {"cmplnt_num": "1", "latitude": "40.7644", "longitude": "-73.9236"},
        {"cmplnt_num": "2", "latitude": "40.7645", "longitude": "-73.9237"},
    ]

    rows = compute_safety_factor(complaints, [ASTORIA, FAR_NEIGHBORHOOD])
    by_neighborhood = {r.neighborhood_id: r for r in rows}

    assert by_neighborhood["Astoria"].raw_value == 2.0
    assert by_neighborhood["Inwood"].raw_value == 0.0
    assert by_neighborhood["Astoria"].score == 0.0
    assert by_neighborhood["Inwood"].score == 1.0


def test_compute_noise_factor_skips_rows_missing_coordinates() -> None:
    complaints: list[dict[str, Any]] = [
        {"unique_key": "1", "latitude": "40.7644", "longitude": "-73.9236"},
        {"unique_key": "2", "latitude": None, "longitude": None},
    ]

    rows = compute_noise_factor(complaints, [ASTORIA])

    assert rows[0].raw_value == 1.0


def test_compute_safety_factor_no_complaints_returns_neutral_scores() -> None:
    rows = compute_safety_factor([], [ASTORIA, FAR_NEIGHBORHOOD])
    assert all(r.score == 0.5 for r in rows)


def test_compute_safety_factor_ignores_complaints_outside_range_of_every_neighborhood() -> None:
    # Somewhere in the Atlantic Ocean — outside max_km of any tracked
    # neighborhood, so assign_to_nearest returns None for it and it must be
    # dropped rather than miscounted or crashing on a missing dict key.
    complaints = [{"cmplnt_num": "1", "latitude": "35.0", "longitude": "-40.0"}]
    rows = compute_safety_factor(complaints, [ASTORIA])
    assert rows[0].raw_value == 0.0


def test_compute_safety_factor_skips_malformed_coordinates() -> None:
    complaints = [
        {"cmplnt_num": "1", "latitude": "not-a-number", "longitude": "-73.9236"},
        {"cmplnt_num": "2", "latitude": "40.7644", "longitude": "-73.9237"},
    ]
    rows = compute_safety_factor(complaints, [ASTORIA])
    assert rows[0].raw_value == 1.0
