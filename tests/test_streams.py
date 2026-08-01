from typing import Any

import fakeredis
import pytest

from app.streams import consume, ensure_group, produce


class _StopConsuming(Exception):
    """Lets a test break out of `consume`'s otherwise-infinite loop after the
    message under test has been handled."""


def test_produce_returns_entry_id(redis_client: fakeredis.FakeStrictRedis) -> None:
    entry_id = produce(redis_client, "listings.raw", {"external_id": "abc123"})
    assert "-" in entry_id  # Redis stream entry IDs are "<ms>-<seq>"


def test_produce_roundtrips_json_payload(redis_client: fakeredis.FakeStrictRedis) -> None:
    produce(redis_client, "listings.raw", {"external_id": "abc123", "price_cents": 320000})
    entries = redis_client.xrange("listings.raw")
    assert entries is not None
    assert len(entries) == 1
    _entry_id, fields = entries[0]
    assert fields is not None
    data = fields[b"data"]
    assert b'"external_id": "abc123"' in data or b'"external_id":"abc123"' in data


def test_ensure_group_is_idempotent(redis_client: fakeredis.FakeStrictRedis) -> None:
    ensure_group(redis_client, "listings.raw", "processor-group")
    ensure_group(redis_client, "listings.raw", "processor-group")  # must not raise BUSYGROUP
    groups = redis_client.xinfo_groups("listings.raw")
    assert len(groups) == 1


def test_consume_acks_success_and_leaves_failure_pending(
    redis_client: fakeredis.FakeStrictRedis,
) -> None:
    # Both messages land in the stream before `consume` starts, so a single
    # XREADGROUP call delivers them together — no risk of the second blocking
    # call hanging the test waiting for a message that will never arrive.
    produce(redis_client, "listings.raw", {"seq": 1})
    produce(redis_client, "listings.raw", {"seq": 2})
    processed: list[dict[str, Any]] = []

    def handler(payload: dict[str, Any]) -> bool:
        processed.append(payload)
        if payload["seq"] == 2:
            raise _StopConsuming
        return True

    with pytest.raises(_StopConsuming):
        consume(redis_client, "listings.raw", "test-group", "test-consumer", handler, block_ms=100)

    assert processed == [{"seq": 1}, {"seq": 2}]
    pending = redis_client.xpending("listings.raw", "test-group")
    assert pending["pending"] == 1  # seq=2's ack never ran — handler raised first
