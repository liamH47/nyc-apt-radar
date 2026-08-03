import json
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx

from app.clients.rentcast import RentCastClient
from app.jobs.load_market_stats import (
    _bedroom_count_to_type,
    compute_neighborhood_market_stats_rows,
    compute_rent_benchmark_rows,
    fetch_all_market_stats,
)
from app.services.geo import PointId

FIXTURES_DIR = Path(__file__).parent / "fixtures" / "rentcast"


@pytest.mark.parametrize(
    ("bedrooms", "expected"),
    [
        (0, "studio"),
        (1, "1br"),
        (2, "2br"),
        (3, "3br"),
        (4, "4br"),
        (5, "5br"),
        (6, "6br_plus"),
        (10, "6br_plus"),
    ],
)
def test_bedroom_count_to_type_maps_known_counts(bedrooms: int, expected: str) -> None:
    assert _bedroom_count_to_type(bedrooms) == expected


def test_bedroom_count_to_type_returns_none_for_unrecognized() -> None:
    assert _bedroom_count_to_type(-1) is None


def test_compute_rent_benchmark_rows_maps_bedroom_types_and_converts_cents() -> None:
    market_stats: dict[PointId, dict[str, Any]] = {
        "Astoria": {
            "rentalData": {
                "lastUpdatedDate": "2026-07-15",
                "dataByBedrooms": [
                    {"bedrooms": 0, "medianRent": 2100, "averageRent": 2150, "totalListings": 18},
                    {"bedrooms": 1, "medianRent": 2650, "averageRent": 2680, "totalListings": 42},
                ],
            }
        }
    }

    rows = compute_rent_benchmark_rows(market_stats)
    by_bedroom = {r["bedroom_type"]: r for r in rows}

    assert by_bedroom["studio"]["median_rent_cents"] == 210000
    assert by_bedroom["studio"]["average_rent_cents"] == 215000
    assert by_bedroom["studio"]["sample_size"] == 18
    assert by_bedroom["studio"]["source"] == "rentcast_markets"
    assert by_bedroom["studio"]["period"] == "2026-07-15"
    assert by_bedroom["1br"]["median_rent_cents"] == 265000


def test_compute_rent_benchmark_rows_skips_unrecognized_bedroom_counts() -> None:
    market_stats: dict[PointId, dict[str, Any]] = {
        "Astoria": {
            "rentalData": {
                "dataByBedrooms": [
                    {"bedrooms": -1, "medianRent": 999},
                    {"bedrooms": 7, "medianRent": 4500, "totalListings": 2},
                ],
            }
        }
    }

    rows = compute_rent_benchmark_rows(market_stats)

    assert len(rows) == 1
    assert rows[0]["bedroom_type"] == "6br_plus"


def test_compute_rent_benchmark_rows_handles_missing_rental_data() -> None:
    # A dataType=Sale response has no rentalData key at all -- must not crash.
    market_stats: dict[PointId, dict[str, Any]] = {"Astoria": {"saleData": {}}}

    assert compute_rent_benchmark_rows(market_stats) == []


def test_compute_rent_benchmark_rows_against_full_fixture() -> None:
    fixture = json.loads((FIXTURES_DIR / "market_stats_hand_built.json").read_text())
    market_stats: dict[PointId, Any] = {"Astoria": fixture}

    rows = compute_rent_benchmark_rows(market_stats)

    assert len(rows) == 3
    assert {r["bedroom_type"] for r in rows} == {"studio", "1br", "2br"}


def test_compute_neighborhood_market_stats_rows_maps_listing_velocity_fields() -> None:
    market_stats: dict[PointId, dict[str, Any]] = {
        "Astoria": {
            "rentalData": {
                "lastUpdatedDate": "2026-07-15",
                "dataByBedrooms": [
                    {
                        "bedrooms": 1,
                        "medianDaysOnMarket": 28,
                        "averageDaysOnMarket": 34.7,
                        "newListings": 6,
                        "totalListings": 42,
                        "medianRent": 2650,
                        "averageRent": 2680,
                    },
                ],
            }
        }
    }

    rows = compute_neighborhood_market_stats_rows(market_stats)

    assert len(rows) == 1
    row = rows[0]
    assert row["neighborhood_id"] == "Astoria"
    assert row["bedroom_type"] == "1br"
    assert row["median_days_on_market"] == 28
    assert row["average_days_on_market"] == 34.7
    assert row["new_listings_count"] == 6
    assert row["total_listings_count"] == 42
    assert row["median_rent_cents"] == 265000


@respx.mock
def test_fetch_all_market_stats_skips_neighborhoods_without_zip_codes() -> None:
    respx.get(
        "https://api.rentcast.io/v1/markets",
        params={"zipCode": "11102", "dataType": "Rental", "historyRange": "6"},
    ).mock(
        return_value=httpx.Response(200, json={"id": "11102", "zipCode": "11102", "rentalData": {}})
    )

    neighborhood_zip_codes = {"Astoria": ["11102"], "NoZipTracked": []}

    with RentCastClient(api_key="test-key") as rentcast:
        result = fetch_all_market_stats(neighborhood_zip_codes, rentcast)

    assert set(result.keys()) == {"Astoria"}


@respx.mock
def test_fetch_all_market_stats_uses_first_zip_code_per_neighborhood() -> None:
    route = respx.get(
        "https://api.rentcast.io/v1/markets",
        params={"zipCode": "11102", "dataType": "Rental", "historyRange": "6"},
    ).mock(return_value=httpx.Response(200, json={"id": "11102", "zipCode": "11102"}))

    with RentCastClient(api_key="test-key") as rentcast:
        fetch_all_market_stats({"Astoria": ["11102", "11103"]}, rentcast)

    assert route.called
