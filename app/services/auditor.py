import logging
import socket
import time
from typing import Any

import redis

from app.clients.anthropic_client import audit_with_claude
from app.clients.ollama import OllamaAuditError, audit_with_ollama
from app.config import settings
from app.db.models import AuditFlag, Listing, Neighborhood
from app.db.session import get_session
from app.metrics import (
    AUDIT_FALLBACK_TOTAL,
    AUDIT_FLAGS_TOTAL,
    AUDIT_LATENCY_SECONDS,
    AUDIT_REQUESTS_TOTAL,
    LLM_COST_ESTIMATE_USD_TOTAL,
    start_http_server,
)
from app.schemas.audit import AuditRequest, AuditResult
from app.streams import LISTINGS_PENDING_AUDIT_STREAM, consume

logger = logging.getLogger(__name__)

CONSUMER_GROUP = "auditor-group"
METRICS_PORT = 9101

# Rough per-audit cost estimate for claude-haiku-4-5 at typical prompt sizes
# (a few hundred input tokens, short structured output) — good enough for the
# apartment_llm_cost_estimate_usd_total dashboard, not a billing source of truth.
CLAUDE_COST_ESTIMATE_USD = 0.001


def _build_request(session: Any, listing_id: str) -> AuditRequest | None:
    row = (
        session.query(Listing, Neighborhood)
        .outerjoin(Neighborhood, Listing.neighborhood_id == Neighborhood.id)
        .filter(Listing.id == listing_id)
        .one_or_none()
    )
    if row is None:
        return None
    listing, neighborhood = row
    return AuditRequest(
        listing_id=str(listing.id),
        address=listing.address,
        neighborhood=neighborhood.name if neighborhood else None,
        price_cents=listing.current_price_cents,
        bedrooms=float(listing.bedrooms) if listing.bedrooms is not None else None,
        bathrooms=float(listing.bathrooms) if listing.bathrooms is not None else None,
        sqft=listing.sqft,
    )


def _run_audit(request: AuditRequest) -> tuple[AuditResult, str]:
    start = time.monotonic()
    try:
        result = audit_with_ollama(request)
        AUDIT_REQUESTS_TOTAL.labels(backend="ollama").inc()
        AUDIT_LATENCY_SECONDS.labels(backend="ollama").observe(time.monotonic() - start)
        return result, f"ollama:{settings.ollama_model}"
    except OllamaAuditError:
        logger.warning(
            "Ollama audit failed for listing %s, falling back to Claude", request.listing_id
        )
        AUDIT_FALLBACK_TOTAL.inc()

    start = time.monotonic()
    result = audit_with_claude(request)
    AUDIT_REQUESTS_TOTAL.labels(backend="claude").inc()
    AUDIT_LATENCY_SECONDS.labels(backend="claude").observe(time.monotonic() - start)
    LLM_COST_ESTIMATE_USD_TOTAL.inc(CLAUDE_COST_ESTIMATE_USD)
    return result, f"claude:{settings.claude_fallback_model}"


def handle_audit_task(payload: dict[str, Any]) -> bool:
    listing_id = payload["listing_id"]
    run_id = payload["run_id"]

    with get_session() as session:
        request = _build_request(session, listing_id)
        if request is None:
            logger.warning("listing %s no longer exists, skipping audit", listing_id)
            return True

    try:
        result, model_used = _run_audit(request)
    except Exception:
        logger.exception("audit failed for listing %s on both backends", listing_id)
        return False  # leave pending — reclaimed and retried on next run

    with get_session() as session:
        for finding in result.findings:
            session.add(
                AuditFlag(
                    listing_id=listing_id,
                    run_id=run_id,
                    flag_type=finding.flag_type,
                    confidence=finding.confidence,
                    rationale=finding.rationale,
                    model_used=model_used,
                    raw_llm_response=result.model_dump(mode="json"),
                )
            )
            AUDIT_FLAGS_TOTAL.labels(flag_type=finding.flag_type).inc()

    return True


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    start_http_server(METRICS_PORT)
    client = redis.Redis.from_url(settings.redis_url)
    consumer_name = f"auditor-{socket.gethostname()}"
    consume(client, LISTINGS_PENDING_AUDIT_STREAM, CONSUMER_GROUP, consumer_name, handle_audit_task)


if __name__ == "__main__":
    main()
