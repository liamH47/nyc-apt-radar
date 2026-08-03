import json
from pathlib import Path
from typing import Any

from app.jobs.compute_local_neighborhood_scores import compute_neighborhood_scores
from app.local_pipeline import read_latest_snapshot, start_local_run, write_snapshot
from app.services.geo import GeoPoint

ASTORIA = GeoPoint(id="Astoria", lat=40.7643, lon=-73.9235)
INWOOD = GeoPoint(id="Inwood", lat=40.8677, lon=-73.9212)


def test_compute_neighborhood_scores_combines_all_factor_sources() -> None:
    safety_rows: list[dict[str, Any]] = [
        {"neighborhood_id": "Astoria", "score": 0.8},
        {"neighborhood_id": "Inwood", "score": 0.6},
    ]
    noise_rows: list[dict[str, Any]] = [
        {"neighborhood_id": "Astoria", "score": 0.7},
        {"neighborhood_id": "Inwood", "score": 0.5},
    ]
    transit_rows: list[dict[str, Any]] = [
        {"neighborhood_id": "Astoria", "score": 0.9},
        {"neighborhood_id": "Inwood", "score": 0.4},
    ]
    parking_rows: list[dict[str, Any]] = [
        {"neighborhood_id": "Astoria", "parking_ease_score": 0.3},
        {"neighborhood_id": "Inwood", "parking_ease_score": 0.6},
    ]
    commute_rows: list[dict[str, Any]] = [
        {
            "neighborhood_id": "Astoria",
            "job_hub_name": "Hub",
            "transit_score": 0.5,
            "commute_minutes": None,
        },
    ]

    rows = compute_neighborhood_scores(
        safety_rows, noise_rows, transit_rows, parking_rows, commute_rows, [ASTORIA, INWOOD]
    )
    by_neighborhood = {r["neighborhood_id"]: r for r in rows}

    assert by_neighborhood["Astoria"]["score"] is not None
    assert by_neighborhood["Inwood"]["score"] is not None
    components = json.loads(by_neighborhood["Astoria"]["components"])
    assert components["safety"] == 0.8
    assert components["noise"] == 0.7
    assert components["transit_connectivity"] == 0.9
    assert components["parking_ease"] == 0.3
    assert components["commute:Hub"] == 0.5
    # No job populates these this phase -- present as explicit None, not
    # silently dropped from the components dict.
    assert components["walkability"] is None
    assert components["tree_canopy"] is None


def test_compute_neighborhood_scores_neighborhood_missing_from_every_source() -> None:
    rows = compute_neighborhood_scores([], [], [], [], [], [ASTORIA])

    assert rows[0]["neighborhood_id"] == "Astoria"
    assert rows[0]["score"] is None
    notes = json.loads(rows[0]["notes"])
    assert any("not available" in n for n in notes)


def test_compute_neighborhood_scores_ignores_commute_rows_for_untracked_neighborhoods() -> None:
    commute_rows: list[dict[str, Any]] = [
        {
            "neighborhood_id": "SomeOtherPlace",
            "job_hub_name": "Hub",
            "transit_score": 0.9,
            "commute_minutes": None,
        },
    ]

    rows = compute_neighborhood_scores([], [], [], [], commute_rows, [ASTORIA])
    components = json.loads(rows[0]["components"])

    assert rows[0]["neighborhood_id"] == "Astoria"
    assert "commute:Hub" not in components


def test_compute_neighborhood_scores_none_commute_transit_score_excluded_not_poisoned() -> None:
    safety_rows: list[dict[str, Any]] = [{"neighborhood_id": "Astoria", "score": 0.8}]
    commute_rows: list[dict[str, Any]] = [
        {
            "neighborhood_id": "Astoria",
            "job_hub_name": "Hub",
            "transit_score": None,
            "commute_minutes": None,
        },
    ]

    rows = compute_neighborhood_scores(safety_rows, [], [], [], commute_rows, [ASTORIA])

    # Only safety (0.8) counts -- the None-scored commute is excluded from
    # the weighted average entirely, not averaged in as if it were 0.
    assert rows[0]["score"] == 0.8
    components = json.loads(rows[0]["components"])
    assert components["commute:Hub"] is None


def test_compute_neighborhood_scores_survives_real_parquet_round_trip(tmp_path: Path) -> None:
    # A None alongside a real float in the same column comes back from
    # Parquet as NaN unless app.local_pipeline.read_latest_snapshot
    # normalizes it -- this proves the fix holds for this job's actual
    # inputs, not just in isolation. If NaN leaked through here, both
    # assertions below would fail (a NaN-poisoned weighted average is NaN,
    # not the clean value from the one real score that should have counted).
    run = start_local_run()
    write_snapshot(
        "neighborhood_factors_safety",
        [
            {"neighborhood_id": "Astoria", "score": 0.8},
            {"neighborhood_id": "Inwood", "score": None},
        ],
        run=run,
        data_root=tmp_path,
    )
    write_snapshot(
        "neighborhood_commute_times",
        [
            {
                "neighborhood_id": "Astoria",
                "job_hub_name": "Hub",
                "transit_score": None,
                "commute_minutes": None,
            },
            {
                "neighborhood_id": "Inwood",
                "job_hub_name": "Hub",
                "transit_score": 0.5,
                "commute_minutes": None,
            },
        ],
        run=run,
        data_root=tmp_path,
    )

    safety_rows = read_latest_snapshot("neighborhood_factors_safety", data_root=tmp_path)
    commute_rows = read_latest_snapshot("neighborhood_commute_times", data_root=tmp_path)

    rows = compute_neighborhood_scores(safety_rows, [], [], [], commute_rows, [ASTORIA, INWOOD])
    by_neighborhood = {r["neighborhood_id"]: r for r in rows}

    assert by_neighborhood["Astoria"]["score"] == 0.8
    assert by_neighborhood["Inwood"]["score"] == 0.5
