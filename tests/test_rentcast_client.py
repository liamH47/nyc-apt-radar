import json
from pathlib import Path

import httpx
import respx

from app.clients.rentcast import RentCastClient

FIXTURES_DIR = Path(__file__).parent / "fixtures" / "rentcast"


@respx.mock
def test_fetch_rental_listings_combines_results_across_zip_codes() -> None:
    respx.get(
        "https://api.rentcast.io/v1/listings/rental/long-term", params={"zipCode": "11102"}
    ).mock(return_value=httpx.Response(200, json=[{"id": "a"}, {"id": "b"}]))
    respx.get(
        "https://api.rentcast.io/v1/listings/rental/long-term", params={"zipCode": "10001"}
    ).mock(return_value=httpx.Response(200, json=[{"id": "c"}]))

    with RentCastClient(api_key="test-key") as client:
        results = client.fetch_rental_listings(zip_codes=["11102", "10001"])

    assert [r["id"] for r in results] == ["a", "b", "c"]


@respx.mock
def test_fetch_rental_listings_handles_wrapped_results_key() -> None:
    respx.get(
        "https://api.rentcast.io/v1/listings/rental/long-term", params={"zipCode": "11102"}
    ).mock(return_value=httpx.Response(200, json={"results": [{"id": "a"}]}))

    with RentCastClient(api_key="test-key") as client:
        results = client.fetch_rental_listings(zip_codes=["11102"])

    assert results == [{"id": "a"}]


@respx.mock
def test_fetch_rental_listings_sends_api_key_header() -> None:
    route = respx.get(
        "https://api.rentcast.io/v1/listings/rental/long-term", params={"zipCode": "11102"}
    ).mock(return_value=httpx.Response(200, json=[]))

    with RentCastClient(api_key="secret-key") as client:
        client.fetch_rental_listings(zip_codes=["11102"])

    assert route.calls.last.request.headers["X-Api-Key"] == "secret-key"


@respx.mock
def test_fetch_citywide_returns_listing_results() -> None:
    respx.get(
        "https://api.rentcast.io/v1/listings/rental/long-term",
        params={"city": "New York", "state": "NY"},
    ).mock(return_value=httpx.Response(200, json=[{"id": "a"}, {"id": "b"}]))

    with RentCastClient(api_key="test-key") as client:
        results = client.fetch_citywide()

    assert [r["id"] for r in results] == ["a", "b"]


@respx.mock
def test_fetch_citywide_handles_wrapped_results_key() -> None:
    respx.get(
        "https://api.rentcast.io/v1/listings/rental/long-term",
        params={"city": "New York", "state": "NY"},
    ).mock(return_value=httpx.Response(200, json={"results": [{"id": "a"}]}))

    with RentCastClient(api_key="test-key") as client:
        results = client.fetch_citywide()

    assert results == [{"id": "a"}]


@respx.mock
def test_fetch_citywide_sends_custom_city_state_and_limit() -> None:
    route = respx.get(
        "https://api.rentcast.io/v1/listings/rental/long-term",
        params={"city": "Brooklyn", "state": "NY", "limit": "100"},
    ).mock(return_value=httpx.Response(200, json=[]))

    with RentCastClient(api_key="test-key") as client:
        client.fetch_citywide(city="Brooklyn", state="NY", limit=100)

    assert route.called


@respx.mock
def test_fetch_market_stats_returns_parsed_response_shape() -> None:
    # Hand-built fixture matching RentCast's published schema -- see the
    # fixture file's _fixture_note for why this isn't a real capture.
    fixture = json.loads((FIXTURES_DIR / "market_stats_hand_built.json").read_text())
    respx.get(
        "https://api.rentcast.io/v1/markets",
        params={"zipCode": "11102", "dataType": "Rental", "historyRange": "6"},
    ).mock(return_value=httpx.Response(200, json=fixture))

    with RentCastClient(api_key="test-key") as client:
        result = client.fetch_market_stats("11102")

    assert result["zipCode"] == "11102"
    assert "rentalData" in result
    assert len(result["rentalData"]["dataByBedrooms"]) == 3


@respx.mock
def test_fetch_market_stats_sends_custom_data_type_and_history_range() -> None:
    route = respx.get(
        "https://api.rentcast.io/v1/markets",
        params={"zipCode": "10001", "dataType": "All", "historyRange": "12"},
    ).mock(return_value=httpx.Response(200, json={"id": "10001", "zipCode": "10001"}))

    with RentCastClient(api_key="test-key") as client:
        client.fetch_market_stats("10001", data_type="All", history_range_months=12)

    assert route.called
