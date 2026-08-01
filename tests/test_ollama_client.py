from typing import Any
from unittest.mock import patch

import ollama
import pytest

from app.clients.ollama import OllamaAuditError, audit_with_ollama
from app.schemas.audit import AuditRequest

REQUEST = AuditRequest(
    listing_id="11111111-1111-1111-1111-111111111111",
    address="123 Main St",
    neighborhood="Astoria",
    price_cents=250000,
    bedrooms=1.0,
    bathrooms=1.0,
    sqft=600,
)


class _FakeOllamaClient:
    def __init__(
        self, response: dict[str, Any] | None = None, error: Exception | None = None
    ) -> None:
        self._response = response
        self._error = error

    def chat(self, **_kwargs: Any) -> dict[str, Any]:
        if self._error:
            raise self._error
        assert self._response is not None
        return self._response


def _valid_response(listing_id: str) -> dict[str, Any]:
    return {"message": {"content": f'{{"listing_id": "{listing_id}", "findings": []}}'}}


def test_audit_with_ollama_parses_valid_response() -> None:
    fake_client = _FakeOllamaClient(response=_valid_response(REQUEST.listing_id))
    with patch("app.clients.ollama.ollama.Client", return_value=fake_client):
        result = audit_with_ollama(REQUEST)

    assert result.listing_id == REQUEST.listing_id
    assert result.findings == []


def test_audit_with_ollama_raises_on_connection_error() -> None:
    fake_client = _FakeOllamaClient(error=ConnectionError("connection refused"))
    with (
        patch("app.clients.ollama.ollama.Client", return_value=fake_client),
        pytest.raises(OllamaAuditError),
    ):
        audit_with_ollama(REQUEST)


def test_audit_with_ollama_raises_on_response_error() -> None:
    fake_client = _FakeOllamaClient(error=ollama.ResponseError("model not found"))
    with (
        patch("app.clients.ollama.ollama.Client", return_value=fake_client),
        pytest.raises(OllamaAuditError),
    ):
        audit_with_ollama(REQUEST)


def test_audit_with_ollama_raises_on_invalid_json() -> None:
    fake_client = _FakeOllamaClient(response={"message": {"content": "not valid json"}})
    with (
        patch("app.clients.ollama.ollama.Client", return_value=fake_client),
        pytest.raises(OllamaAuditError),
    ):
        audit_with_ollama(REQUEST)


def test_audit_with_ollama_corrects_mismatched_listing_id() -> None:
    fake_client = _FakeOllamaClient(response=_valid_response("some-other-id"))
    with patch("app.clients.ollama.ollama.Client", return_value=fake_client):
        result = audit_with_ollama(REQUEST)

    assert result.listing_id == REQUEST.listing_id
