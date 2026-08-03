from pathlib import Path

from app.jobs.records import (
    NeighborhoodCommuteRow,
    NeighborhoodFactorRow,
    load_job_hub_geopoints,
    load_neighborhood_geopoints,
)


def test_load_neighborhood_geopoints_from_real_seed_file() -> None:
    points = load_neighborhood_geopoints()

    assert len(points) == 11
    names = {p.id for p in points}
    assert "Astoria" in names
    astoria = next(p for p in points if p.id == "Astoria")
    assert 40.7 < astoria.lat < 40.8
    assert -74.0 < astoria.lon < -73.9


def test_load_neighborhood_geopoints_skips_rows_missing_centroid(tmp_path: Path) -> None:
    yaml_path = tmp_path / "neighborhoods.yaml"
    yaml_path.write_text(
        "- borough: Queens\n"
        "  name: HasCentroid\n"
        "  centroid_lat: 40.7\n"
        "  centroid_lon: -73.9\n"
        "- borough: Queens\n"
        "  name: NoCentroid\n",
        encoding="utf-8",
    )

    points = load_neighborhood_geopoints(yaml_path)

    assert len(points) == 1
    assert points[0].id == "HasCentroid"


def test_load_job_hub_geopoints_from_real_seed_file() -> None:
    points = load_job_hub_geopoints()

    assert len(points) == 10
    names = {p.id for p in points}
    assert "Flatiron/Union Square" in names
    flatiron = next(p for p in points if p.id == "Flatiron/Union Square")
    assert 40.7 < flatiron.lat < 40.8
    assert -74.0 < flatiron.lon < -73.9


def test_neighborhood_factor_row_to_dict_round_trips() -> None:
    row = NeighborhoodFactorRow(
        neighborhood_id=1,
        factor_type="safety",
        score=0.8,
        raw_value=12.0,
        raw_unit="complaints_within_1.5km",
        source_dataset="5uac-w243",
    )
    assert row.to_dict() == {
        "neighborhood_id": 1,
        "factor_type": "safety",
        "score": 0.8,
        "raw_value": 12.0,
        "raw_unit": "complaints_within_1.5km",
        "source_dataset": "5uac-w243",
    }


def test_neighborhood_commute_row_to_dict_round_trips() -> None:
    row = NeighborhoodCommuteRow(
        neighborhood_id=1,
        job_hub_name="Flatiron/Union Square",
        method="gtfs_proxy",
        transit_score=0.6,
        commute_minutes=None,
    )
    assert row.to_dict()["method"] == "gtfs_proxy"
    assert row.to_dict()["commute_minutes"] is None
