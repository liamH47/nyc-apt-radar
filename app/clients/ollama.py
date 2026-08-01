import json

import ollama
from pydantic import ValidationError

from app.config import settings
from app.schemas.audit import AuditRequest, AuditResult

SYSTEM_PROMPT = (
    "You are auditing NYC apartment rental listings for data-quality problems. "
    "Given a single listing's fields, decide whether it looks like a likely duplicate, "
    "a likely scam (price far below market for the area/size, vague/generic description), "
    "is missing important information, or has a price anomaly relative to its neighborhood. "
    "Only raise findings you're reasonably confident about — an empty findings list is a "
    "valid and common answer. Respond with JSON matching the given schema."
)


class OllamaAuditError(Exception):
    """Raised on timeout, connection failure, or a response that fails schema
    validation — the caller (auditor service) treats this as 'fall through to Claude'."""


def audit_with_ollama(request: AuditRequest) -> AuditResult:
    client = ollama.Client(host=settings.ollama_host, timeout=settings.ollama_timeout_seconds)
    try:
        response = client.chat(
            model=settings.ollama_model,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": request.model_dump_json()},
            ],
            format=AuditResult.model_json_schema(),
        )
    except (ollama.ResponseError, TimeoutError, ConnectionError) as exc:
        raise OllamaAuditError(f"Ollama call failed: {exc}") from exc

    content = response["message"]["content"]
    try:
        result = AuditResult.model_validate(json.loads(content))
    except (ValidationError, json.JSONDecodeError) as exc:
        raise OllamaAuditError(f"Ollama returned invalid AuditResult JSON: {exc}") from exc

    if result.listing_id != request.listing_id:
        result = result.model_copy(update={"listing_id": request.listing_id})
    return result
