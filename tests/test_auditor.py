from unittest.mock import patch

from app.clients.ollama import OllamaAuditError
from app.schemas.audit import AuditRequest, AuditResult
from app.services.auditor import _run_audit

REQUEST = AuditRequest(
    listing_id="11111111-1111-1111-1111-111111111111",
    address="123 Main St",
    neighborhood="Astoria",
    price_cents=250000,
    bedrooms=1.0,
    bathrooms=1.0,
    sqft=600,
)


def test_run_audit_uses_ollama_when_it_succeeds() -> None:
    expected = AuditResult(listing_id=REQUEST.listing_id, findings=[])
    with (
        patch("app.services.auditor.audit_with_ollama", return_value=expected) as mock_ollama,
        patch("app.services.auditor.audit_with_claude") as mock_claude,
    ):
        result, model_used = _run_audit(REQUEST)

    assert result == expected
    assert model_used.startswith("ollama:")
    mock_ollama.assert_called_once_with(REQUEST)
    mock_claude.assert_not_called()


def test_run_audit_falls_back_to_claude_on_ollama_timeout() -> None:
    expected = AuditResult(listing_id=REQUEST.listing_id, findings=[])
    with (
        patch("app.services.auditor.audit_with_ollama", side_effect=OllamaAuditError("timeout")),
        patch("app.services.auditor.audit_with_claude", return_value=expected) as mock_claude,
    ):
        result, model_used = _run_audit(REQUEST)

    assert result == expected
    assert model_used.startswith("claude:")
    mock_claude.assert_called_once_with(REQUEST)


def test_run_audit_falls_back_to_claude_on_invalid_ollama_json() -> None:
    expected = AuditResult(listing_id=REQUEST.listing_id, findings=[])
    with (
        patch(
            "app.services.auditor.audit_with_ollama",
            side_effect=OllamaAuditError("invalid JSON"),
        ),
        patch("app.services.auditor.audit_with_claude", return_value=expected),
    ):
        result, _ = _run_audit(REQUEST)

    assert result == expected
