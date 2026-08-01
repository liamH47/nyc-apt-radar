from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram, push_to_gateway
from prometheus_client import start_http_server as _start_http_server

from app.config import settings

registry = CollectorRegistry()

STAGE_DURATION_SECONDS = Histogram(
    "apartment_pipeline_stage_duration_seconds",
    "Duration of a pipeline stage",
    ["stage"],
    registry=registry,
)
LISTINGS_FETCHED_TOTAL = Counter(
    "apartment_listings_fetched_total",
    "Listings fetched from a source",
    ["source", "status"],
    registry=registry,
)
LISTINGS_NEW_TOTAL = Counter(
    "apartment_listings_new_total", "New listings written", ["source"], registry=registry
)
LISTINGS_UPDATED_TOTAL = Counter(
    "apartment_listings_updated_total", "Existing listings updated", ["source"], registry=registry
)
SCRAPE_BLOCKED_TOTAL = Counter(
    "apartment_scrape_blocked_total",
    "Tier-2 scrape requests blocked/rejected by the source",
    ["source"],
    registry=registry,
)
AUDIT_REQUESTS_TOTAL = Counter(
    "apartment_audit_requests_total", "LLM audit requests issued", ["backend"], registry=registry
)
AUDIT_FALLBACK_TOTAL = Counter(
    "apartment_audit_fallback_total", "Ollama -> Claude fallbacks", registry=registry
)
AUDIT_LATENCY_SECONDS = Histogram(
    "apartment_audit_latency_seconds", "LLM audit call latency", ["backend"], registry=registry
)
AUDIT_FLAGS_TOTAL = Counter(
    "apartment_audit_flags_total", "Audit flags raised", ["flag_type"], registry=registry
)
LLM_COST_ESTIMATE_USD_TOTAL = Counter(
    "apartment_llm_cost_estimate_usd_total", "Estimated cumulative Claude spend", registry=registry
)
DISK_USAGE_BYTES = Gauge(
    "apartment_disk_usage_bytes", "Docker volume disk usage", ["volume"], registry=registry
)
PIPELINE_RUN_STATUS = Gauge(
    "apartment_pipeline_run_status",
    "1=success, 0.5=partial_failure, 0=failed, pushed at end of run",
    registry=registry,
)


def start_http_server(port: int) -> None:
    _start_http_server(port, registry=registry)


def push_job_metrics(job_name: str) -> None:
    """One-shot worker jobs push their metrics here on exit since Prometheus
    can't scrape a container that has already exited."""
    gateway_addr = settings.pushgateway_url.removeprefix("http://")
    push_to_gateway(gateway_addr, job=job_name, registry=registry)
