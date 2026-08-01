from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from app.clients.anthropic_client import audit_with_claude
from app.schemas.audit import AuditRequest, AuditResult

REQUEST = AuditRequest(
    listing_id="11111111-1111-1111-1111-111111111111",
    address="123 Main St",
    neighborhood="Astoria",
    price_cents=250000,
    bedrooms=1.0,
    bathrooms=1.0,
    sqft=600,
)


def _fake_anthropic_client(parsed_output: AuditResult | None) -> Any:
    fake_client = MagicMock()
    fake_client.messages.parse.return_value = SimpleNamespace(parsed_output=parsed_output)
    return fake_client


def test_audit_with_claude_returns_parsed_result() -> None:
    expected = AuditResult(listing_id=REQUEST.listing_id, findings=[])
    with patch(
        "app.clients.anthropic_client.anthropic.Anthropic",
        return_value=_fake_anthropic_client(expected),
    ):
        result = audit_with_claude(REQUEST)

    assert result == expected


def test_audit_with_claude_corrects_mismatched_listing_id() -> None:
    mismatched = AuditResult(listing_id="some-other-id", findings=[])
    with patch(
        "app.clients.anthropic_client.anthropic.Anthropic",
        return_value=_fake_anthropic_client(mismatched),
    ):
        result = audit_with_claude(REQUEST)

    assert result.listing_id == REQUEST.listing_id


def test_audit_with_claude_raises_on_none_parsed_output() -> None:
    with (
        patch(
            "app.clients.anthropic_client.anthropic.Anthropic",
            return_value=_fake_anthropic_client(None),
        ),
        pytest.raises(RuntimeError),
    ):
        audit_with_claude(REQUEST)
