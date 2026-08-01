from typing import Any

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


class RentCastClient:
    def __init__(self, api_key: str | None = None, timeout: float = 30.0) -> None:
        self._api_key = api_key if api_key is not None else settings.rentcast_api_key
        self._client = httpx.Client(
            base_url=RENTCAST_BASE_URL,
            headers={"X-Api-Key": self._api_key, "Accept": "application/json"},
            timeout=timeout,
        )

    def fetch_rental_listings(self, zip_codes: list[str] | None = None) -> list[dict[str, Any]]:
        """One call per zip code in the free-tier /listings/rental/long-term endpoint.
        Callers are responsible for staying within the monthly quota — see
        docs/data-sourcing-and-ethics.md."""
        results: list[dict[str, Any]] = []
        for zip_code in zip_codes or DEFAULT_ZIP_CODES:
            response = self._client.get(
                "/listings/rental/long-term", params={"zipCode": zip_code, "status": "Active"}
            )
            response.raise_for_status()
            payload = response.json()
            results.extend(payload if isinstance(payload, list) else payload.get("results", []))
        return results

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "RentCastClient":
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()
