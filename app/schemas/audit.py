from typing import Literal

from pydantic import BaseModel, Field

FlagType = Literal["likely_duplicate", "likely_scam", "missing_info", "price_anomaly"]


class AuditRequest(BaseModel):
    """What gets sent to the LLM (Ollama or Claude) for a single listing audit."""

    listing_id: str
    address: str | None
    neighborhood: str | None
    price_cents: int | None
    bedrooms: float | None
    bathrooms: float | None
    sqft: int | None
    description_excerpt: str | None = None


class AuditFinding(BaseModel):
    flag_type: FlagType
    confidence: float = Field(ge=0.0, le=1.0)
    rationale: str


class AuditResult(BaseModel):
    """Structured, Pydantic-validated LLM output. The same schema validates both
    the Ollama and Claude code paths so there is exactly one validation boundary."""

    listing_id: str
    findings: list[AuditFinding] = Field(default_factory=list)
