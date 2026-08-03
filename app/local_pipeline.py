"""File-based mirror of app/pipeline_run.py used only while Docker/Postgres is
unavailable (see docs/local-data-phase.md). Deliberately the same shape
(start/log_event/stage) so swapping to the real Postgres-backed pipeline_run
module later is a mechanical rename, not a redesign.

pandas is confined entirely to this file's two I/O functions
(write_snapshot/read_latest_snapshot) — every other new module in this phase
works on plain dataclasses/dicts so it stays fully mypy --strict clean and
doesn't depend on the `localdata` extra (uv sync --group localdata).
"""

import json
import math
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, cast

import pandas as pd

DEFAULT_DATA_ROOT = Path("data")

EventLevel = Literal["info", "warn", "error"]
Layer = Literal["raw", "processed"]


@dataclass(frozen=True)
class LocalRun:
    run_id: str
    started_at: datetime


def start_local_run(now: datetime | None = None) -> LocalRun:
    ts = now or datetime.now(UTC)
    return LocalRun(run_id=ts.strftime("%Y%m%dT%H%M%SZ"), started_at=ts)


def log_event(
    run: LocalRun,
    stage_name: str,
    level: EventLevel,
    message: str,
    *,
    data_root: Path = DEFAULT_DATA_ROOT,
) -> None:
    manifest_path = data_root / "runs" / "manifest.jsonl"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    entry = {
        "run_id": run.run_id,
        "stage": stage_name,
        "level": level,
        "message": message,
        "logged_at": datetime.now(UTC).isoformat(),
    }
    with manifest_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry) + "\n")


@contextmanager
def stage(run: LocalRun, stage_name: str, *, data_root: Path = DEFAULT_DATA_ROOT) -> Iterator[None]:
    """Times a stage and logs exactly one info/error event with the elapsed
    duration — never crashes the caller, but always records failure before
    re-raising (same "circuit breaker, not crash" ethos as the rest of this
    project's job orchestration)."""
    start = time.monotonic()
    try:
        yield
    except Exception as exc:
        elapsed = time.monotonic() - start
        log_event(
            run,
            stage_name,
            "error",
            f"{stage_name} failed after {elapsed:.2f}s: {exc}",
            data_root=data_root,
        )
        raise
    else:
        elapsed = time.monotonic() - start
        log_event(
            run,
            stage_name,
            "info",
            f"{stage_name} completed in {elapsed:.2f}s",
            data_root=data_root,
        )


def write_snapshot(
    dataset: str,
    records: list[dict[str, Any]],
    *,
    layer: Layer = "raw",
    run: LocalRun | None = None,
    data_root: Path = DEFAULT_DATA_ROOT,
) -> Path:
    """Write `records` as a Parquet file. `layer='raw'` (default) writes one
    timestamped, append-only file per run under raw/<dataset>/ — the local
    analog of a captured API response. `layer='processed'` overwrites the
    single "current" file under processed/<dataset>.parquet — the local
    analog of a computed rollup table."""
    if layer == "raw":
        if run is None:
            raise ValueError("run is required when layer='raw'")
        path = data_root / "raw" / dataset / f"{run.run_id}.parquet"
    else:
        path = data_root / "processed" / f"{dataset}.parquet"

    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame.from_records(records).to_parquet(path, index=False)
    return path


def _nan_to_none(value: Any) -> Any:
    # A column written with a None in one row and a real float in another
    # gets a float64 dtype, and pandas has no way to represent None in a
    # float column -- it silently becomes NaN on write, and NaN is not None
    # (nan is None -> False), which would silently defeat every `is None`
    # check in app/services/scoring.py. Restore real None on the way back out
    # so read_latest_snapshot's callers can trust `is None` again.
    if isinstance(value, float) and math.isnan(value):
        return None
    return value


def read_latest_snapshot(
    dataset: str, *, layer: Layer = "raw", data_root: Path = DEFAULT_DATA_ROOT
) -> list[dict[str, Any]]:
    """Read back the most recent snapshot written by write_snapshot for the
    same (dataset, layer). Returns [] if nothing has been written yet —
    callers should treat "no data yet" as a normal, not-crash-worthy state."""
    if layer == "raw":
        dataset_dir = data_root / "raw" / dataset
        if not dataset_dir.is_dir():
            return []
        files = sorted(dataset_dir.glob("*.parquet"))
        if not files:
            return []
        path = files[-1]
    else:
        path = data_root / "processed" / f"{dataset}.parquet"
        if not path.exists():
            return []

    # Written exclusively by write_snapshot, which only ever writes str keys —
    # pandas-stubs types to_dict("records") as dict[Hashable, Any] regardless.
    records = cast("list[dict[str, Any]]", pd.read_parquet(path).to_dict("records"))
    return [{k: _nan_to_none(v) for k, v in row.items()} for row in records]
