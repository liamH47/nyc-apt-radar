"""End-of-night job: finalizes today's pipeline_runs row (status + finished_at),
pushes the run-status gauge, and posts a Discord summary — the 'peace of mind'
ping so the daily state is visible without logging into anything.
"""

import logging
from datetime import UTC, datetime

import httpx
from sqlalchemy.orm import Session

from app.config import settings
from app.db.models import AuditFlag, PipelineRun, PipelineRunEvent
from app.db.session import get_session
from app.metrics import PIPELINE_RUN_STATUS, push_job_metrics
from app.pipeline_run import get_or_create_run

logger = logging.getLogger(__name__)


def _finalize_status(session: Session, run: PipelineRun) -> str:
    error_count = (
        session.query(PipelineRunEvent)
        .filter(PipelineRunEvent.run_id == run.id, PipelineRunEvent.level == "error")
        .count()
    )
    if error_count == 0:
        status = "success"
    elif run.records_fetched_rentcast or run.records_scraped or run.records_enriched:
        status = "partial_failure"
    else:
        status = "failed"
    run.status = status
    run.finished_at = datetime.now(UTC)
    return status


def _post_discord_summary(run: PipelineRun, status: str, flag_count: int) -> None:
    if not settings.discord_webhook_url:
        logger.info("no DISCORD_WEBHOOK_URL configured, skipping notification")
        return

    status_emoji = {"success": "✅", "partial_failure": "⚠️", "failed": "❌"}.get(status, "?")
    message = (
        f"{status_emoji} NYC Apartment Radar — {run.run_date}\n"
        f"RentCast: {run.records_fetched_rentcast} | Scraped: {run.records_scraped} | "
        f"Enriched: {run.records_enriched} | Audited: {run.records_audited}\n"
        f"Ollama: {run.ollama_used_count} | Claude fallback: {run.claude_fallback_count}\n"
        f"Audit flags raised: {flag_count}\n"
        f"Status: {status}"
    )
    try:
        httpx.post(settings.discord_webhook_url, json={"content": message}, timeout=10.0)
    except httpx.HTTPError:
        logger.exception("failed to post Discord notification")


def main() -> None:
    logging.basicConfig(level=logging.INFO)

    with get_session() as session:
        run = get_or_create_run(session)
        status = _finalize_status(session, run)
        flag_count = session.query(AuditFlag).filter(AuditFlag.run_id == run.id).count()
        PIPELINE_RUN_STATUS.set({"success": 1.0, "partial_failure": 0.5}.get(status, 0.0))
        run_snapshot = run

    _post_discord_summary(run_snapshot, status, flag_count)
    push_job_metrics("notify")


if __name__ == "__main__":
    main()
