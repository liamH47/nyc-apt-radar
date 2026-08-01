"""Shared helper so each one-shot job (fetch/scrape/enrich/audit-drain/notify)
records into the same nightly `pipeline_runs` row rather than each stage owning
its own run. Jobs are scheduled sequentially by ofelia (never concurrently), so
a plain read-modify-write is sufficient — no row locking needed."""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime

from sqlalchemy.orm import Session

from app.db.models import PipelineRun, PipelineRunEvent
from app.metrics import STAGE_DURATION_SECONDS


def get_or_create_run(session: Session, run_date: date | None = None) -> PipelineRun:
    run_date = run_date or datetime.now(UTC).date()
    run = session.query(PipelineRun).filter_by(run_date=run_date).one_or_none()
    if run is None:
        run = PipelineRun(run_date=run_date, started_at=datetime.now(UTC), status="running")
        session.add(run)
        session.flush()
    return run


def log_event(session: Session, run: PipelineRun, stage: str, level: str, message: str) -> None:
    session.add(PipelineRunEvent(run_id=run.id, stage=stage, level=level, message=message))


@contextmanager
def stage(session: Session, run: PipelineRun, stage_name: str) -> Iterator[None]:
    """Times a stage, records it into `stage_timings`, and logs success/failure
    as a `pipeline_run_events` row — without ever marking the whole run failed
    just because one stage had a bad night (see docs/architecture.md)."""
    start = datetime.now(UTC)
    try:
        yield
        log_event(session, run, stage_name, "info", f"{stage_name} completed")
    except Exception as exc:
        log_event(session, run, stage_name, "error", f"{stage_name} failed: {exc}")
        raise
    finally:
        elapsed = (datetime.now(UTC) - start).total_seconds()
        timings = dict(run.stage_timings or {})
        timings[f"{stage_name}_s"] = elapsed
        run.stage_timings = timings
        STAGE_DURATION_SECONDS.labels(stage=stage_name).observe(elapsed)
