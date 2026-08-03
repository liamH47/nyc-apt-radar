import json
from pathlib import Path
from typing import Any

import pytest

from app.local_pipeline import (
    log_event,
    read_latest_snapshot,
    stage,
    start_local_run,
    write_snapshot,
)


def test_start_local_run_generates_sortable_run_id() -> None:
    run = start_local_run()
    assert run.run_id
    # ISO-basic timestamp format sorts lexicographically the same as chronologically
    assert run.run_id[8] == "T"
    assert run.run_id.endswith("Z")


def test_write_snapshot_raw_then_read_latest_snapshot_round_trips(tmp_path: Path) -> None:
    run = start_local_run()
    records = [{"id": 1, "name": "Astoria"}, {"id": 2, "name": "Bushwick"}]

    write_snapshot("neighborhoods", records, run=run, data_root=tmp_path)
    result = read_latest_snapshot("neighborhoods", data_root=tmp_path)

    assert result == records


def test_write_snapshot_raw_requires_a_run(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="run is required"):
        write_snapshot("neighborhoods", [{"id": 1}], layer="raw", run=None, data_root=tmp_path)


def test_read_latest_snapshot_returns_empty_list_when_nothing_written(tmp_path: Path) -> None:
    assert read_latest_snapshot("nonexistent", data_root=tmp_path) == []


def test_read_latest_snapshot_picks_the_most_recent_of_multiple_runs(tmp_path: Path) -> None:
    old_run = start_local_run()
    write_snapshot("x", [{"v": "old"}], run=old_run, data_root=tmp_path)

    # Force a distinct, later run_id so ordering is unambiguous.
    new_run = start_local_run()
    object.__setattr__(new_run, "run_id", old_run.run_id + "1")
    write_snapshot("x", [{"v": "new"}], run=new_run, data_root=tmp_path)

    assert read_latest_snapshot("x", data_root=tmp_path) == [{"v": "new"}]


def test_read_latest_snapshot_restores_none_in_a_numeric_column(tmp_path: Path) -> None:
    # A None alongside a real float in the same column forces float64 dtype,
    # and pandas has no way to store None in that dtype -- it becomes NaN on
    # write. Callers rely on `is None` (see app/services/scoring.py), so this
    # must come back as None, not NaN (nan is None -> False).
    run = start_local_run()
    records: list[dict[str, Any]] = [
        {"neighborhood_id": "Astoria", "score": 0.8, "transit_score": None},
        {"neighborhood_id": "Inwood", "score": None, "transit_score": 0.4},
    ]

    write_snapshot("scores_with_gaps", records, run=run, data_root=tmp_path)
    result = read_latest_snapshot("scores_with_gaps", data_root=tmp_path)

    assert result == records
    assert result[0]["transit_score"] is None
    assert result[1]["score"] is None


def test_write_snapshot_processed_overwrites_rather_than_accumulates(tmp_path: Path) -> None:
    write_snapshot("scores", [{"v": 1}], layer="processed", data_root=tmp_path)
    write_snapshot("scores", [{"v": 2}], layer="processed", data_root=tmp_path)

    assert read_latest_snapshot("scores", layer="processed", data_root=tmp_path) == [{"v": 2}]


def test_log_event_appends_jsonl_entries(tmp_path: Path) -> None:
    run = start_local_run()
    log_event(run, "fetch", "info", "started", data_root=tmp_path)
    log_event(run, "fetch", "warn", "slow response", data_root=tmp_path)

    lines = (tmp_path / "runs" / "manifest.jsonl").read_text(encoding="utf-8").splitlines()
    entries = [json.loads(line) for line in lines]

    assert len(entries) == 2
    assert entries[0]["level"] == "info"
    assert entries[1]["level"] == "warn"
    assert all(e["run_id"] == run.run_id for e in entries)


def test_stage_logs_info_event_on_success(tmp_path: Path) -> None:
    run = start_local_run()

    with stage(run, "my_stage", data_root=tmp_path):
        pass

    lines = (tmp_path / "runs" / "manifest.jsonl").read_text(encoding="utf-8").splitlines()
    entry = json.loads(lines[0])
    assert entry["level"] == "info"
    assert "completed" in entry["message"]


def test_stage_logs_error_event_and_reraises_on_failure(tmp_path: Path) -> None:
    run = start_local_run()

    with pytest.raises(RuntimeError, match="boom"), stage(run, "my_stage", data_root=tmp_path):
        raise RuntimeError("boom")

    lines = (tmp_path / "runs" / "manifest.jsonl").read_text(encoding="utf-8").splitlines()
    entry = json.loads(lines[0])
    assert entry["level"] == "error"
    assert "failed" in entry["message"]
    assert "boom" in entry["message"]
