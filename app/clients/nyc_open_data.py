"""Shared client for Socrata-based open-data portals — free, no auth required
for reasonable request volume. Despite the module name (most datasets this
project uses are NYC's), Socrata is a multi-tenant platform: some relevant
datasets (e.g. MTA subway ridership) are hosted on data.ny.gov instead of
data.cityofnewyork.us, so the base URL is a parameter, not hardcoded.
See docs/data-sourcing-and-ethics.md tier 3.
"""

import logging
from typing import Any

import httpx

logger = logging.getLogger(__name__)

NYC_OPEN_DATA_BASE_URL = "https://data.cityofnewyork.us/resource"
NY_STATE_OPEN_DATA_BASE_URL = "https://data.ny.gov/resource"


def fetch_dataset(
    dataset_id: str,
    params: dict[str, Any] | None = None,
    page_size: int = 5000,
    max_pages: int = 20,
    timeout: float = 30.0,
    base_url: str = NYC_OPEN_DATA_BASE_URL,
) -> list[dict[str, Any]]:
    """Fetch all rows from a Socrata dataset matching `params`, paginating via
    $limit/$offset. Stops when a page comes back shorter than `page_size`
    (the last page) or after `max_pages` — whichever comes first, so a
    misbehaving/huge dataset can't cause an unbounded fetch.

    `params` may include Socrata query clauses like `$where`, `$select`,
    `$q` — anything except `$limit`/`$offset`, which this function owns.
    Pass `base_url=NY_STATE_OPEN_DATA_BASE_URL` for data.ny.gov-hosted
    datasets (e.g. MTA ridership).
    """
    url = f"{base_url}/{dataset_id}.json"
    base_params = dict(params or {})

    records: list[dict[str, Any]] = []
    with httpx.Client(timeout=timeout) as client:
        for page in range(max_pages):
            page_params = {**base_params, "$limit": page_size, "$offset": page * page_size}
            response = client.get(url, params=page_params)
            response.raise_for_status()
            rows: list[dict[str, Any]] = response.json()
            records.extend(rows)
            if len(rows) < page_size:
                break
        else:
            logger.warning(
                "fetch_dataset(%s) hit max_pages=%d without reaching a short page — "
                "result may be truncated",
                dataset_id,
                max_pages,
            )

    return records
