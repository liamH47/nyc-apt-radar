import anthropic

from app.config import settings
from app.schemas.audit import AuditRequest, AuditResult

SYSTEM_PROMPT = (
    "You are auditing NYC apartment rental listings for data-quality problems. "
    "Given a single listing's fields, decide whether it looks like a likely duplicate, "
    "a likely scam (price far below market for the area/size, vague/generic description), "
    "is missing important information, or has a price anomaly relative to its neighborhood. "
    "Only raise findings you're reasonably confident about — an empty findings list is a "
    "valid and common answer."
)


def audit_with_claude(request: AuditRequest) -> AuditResult:
    client = anthropic.Anthropic(api_key=settings.anthropic_api_key)
    response = client.messages.parse(
        model=settings.claude_fallback_model,
        max_tokens=1024,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": request.model_dump_json()}],
        output_format=AuditResult,
    )
    result = response.parsed_output
    if result is None:
        # e.g. stop_reason == "refusal" — no parsed output to recover.
        raise RuntimeError(f"Claude returned no parsed output for listing {request.listing_id}")
    if result.listing_id != request.listing_id:
        result = result.model_copy(update={"listing_id": request.listing_id})
    return result
