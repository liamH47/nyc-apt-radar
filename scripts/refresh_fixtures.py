"""One-off script that captures small, trimmed samples of every real NYC/NY
Open Data dataset this project uses, saving them as test fixtures. Safe to
re-run anytime — every dataset here is free and requires no auth, so this
never touches a quota. Lives outside tests/ and isn't named test_*, so
pytest never collects it.

Run with: uv run python scripts/refresh_fixtures.py
"""

import json
from pathlib import Path

from app.clients.nyc_open_data import NY_STATE_OPEN_DATA_BASE_URL, fetch_dataset

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "nyc_open_data"
SAMPLE_SIZE = 30

# (fixture_name, dataset_id, base_url_override)
DATASETS: list[tuple[str, str, str | None]] = [
    ("parking_regulations", "nfid-uabd", None),
    ("parking_meters", "693u-uax6", None),
    ("parking_meter_zones", "da76-p95d", None),
    ("nypd_complaints", "5uac-w243", None),
    ("complaints_311", "erm2-nwe9", None),
    ("subway_ridership", "5wq4-mkjj", NY_STATE_OPEN_DATA_BASE_URL),
]


def main() -> None:
    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)
    for name, dataset_id, base_url in DATASETS:
        print(f"Fetching {name} ({dataset_id})...")
        try:
            kwargs = {"base_url": base_url} if base_url else {}
            records = fetch_dataset(dataset_id, page_size=SAMPLE_SIZE, max_pages=1, **kwargs)
        except Exception as exc:  # best-effort capture script: report and continue past failures
            print(f"  FAILED: {exc}")
            continue

        out_path = FIXTURES_DIR / f"{name}.json"
        out_path.write_text(json.dumps(records, indent=2), encoding="utf-8")
        print(f"  wrote {len(records)} rows -> {out_path}")
        if records:
            print(f"  fields: {sorted(records[0].keys())}")


if __name__ == "__main__":
    main()
