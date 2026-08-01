import httpx
import respx

from app.clients.rentcast import RentCastClient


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
