from typing import Any, Literal

import httpx

from app.config import settings

RENTCAST_BASE_URL = "https://api.rentcast.io/v1"

# NYC zip codes covered by the nightly RentCast pull. Keep this list short —
# RentCast's free tier is 50 calls/month and we budget ~1 call/night, but a
# single call can return up to ~500 results, so zip breadth matters more than
# call count. Extend deliberately, not casually.
DEFAULT_ZIP_CODES = [
    "11102",  # Astoria
    "11101",  # Long Island City
    "11211",  # Williamsburg
    "11221",  # Bushwick
    "11215",  # Park Slope
    "10026",  # Harlem
]


def _extract_results(payload: Any) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = (
        payload if isinstance(payload, list) else payload.get("results", [])
    )
    return result


class RentCastClient:
    def __init__(self, api_key: str | None = None, timeout: float = 30.0) -> None:
        self._api_key = api_key if api_key is not None else settings.rentcast_api_key
        self._client = httpx.Client(
            base_url=RENTCAST_BASE_URL,
            headers={"X-Api-Key": self._api_key, "Accept": "application/json"},
            timeout=timeout,
        )

    def fetch_rental_listings(self, zip_codes: list[str] | None = None) -> list[dict[str, Any]]:
        """One call per zip code in the free-tier /listings/rental/long-term endpoint —
        len(zip_codes) calls, not one. Callers are responsible for staying within the
        monthly quota — see docs/data-sourcing-and-ethics.md for the cadence this is
        budgeted against."""
        results: list[dict[str, Any]] = []
        for zip_code in zip_codes or DEFAULT_ZIP_CODES:
            response = self._client.get(
                "/listings/rental/long-term", params={"zipCode": zip_code, "status": "Active"}
            )
            response.raise_for_status()
            results.extend(_extract_results(response.json()))
        return results

    def fetch_citywide(
        self, city: str = "New York", state: str = "NY", limit: int = 500
    ) -> list[dict[str, Any]]:
        """One call covering the whole city via city+state params (up to ~500
        results/call) — a breadth supplement to fetch_rental_listings's fixed
        zip list, which only ever sees the neighborhoods already tracked in
        DEFAULT_ZIP_CODES. See docs/data-sourcing-and-ethics.md for the
        combined cadence budget."""
        response = self._client.get(
            "/listings/rental/long-term",
            params={"city": city, "state": state, "status": "Active", "limit": limit},
        )
        response.raise_for_status()
        return _extract_results(response.json())

    def fetch_market_stats(
        self,
        zip_code: str,
        data_type: Literal["All", "Sale", "Rental"] = "Rental",
        history_range_months: int = 6,
    ) -> dict[str, Any]:
        """GET /markets -- aggregate rent + listing-velocity stats for one
        zip code, segmented by bedroom count (`rentalData.dataByBedrooms[]`).
        Response shape confirmed against RentCast's public API reference
        (developers.rentcast.io/reference/market-statistics) but NOT yet
        against a real captured response -- no API key exists yet to
        spike-test it (see docs/data-sourcing-and-ethics.md). Re-validate
        against a real response the moment the key exists."""
        response = self._client.get(
            "/markets",
            params={
                "zipCode": zip_code,
                "dataType": data_type,
                "historyRange": history_range_months,
            },
        )
        response.raise_for_status()
        result: dict[str, Any] = response.json()
        return result

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "RentCastClient":
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()
