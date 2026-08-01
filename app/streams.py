import json
import logging
from collections.abc import Callable
from typing import Any, cast

import redis

logger = logging.getLogger(__name__)

LISTINGS_RAW_STREAM = "listings.raw"
LISTINGS_PENDING_AUDIT_STREAM = "listings.pending_audit"

# How long a message can sit claimed-but-unacked by another consumer before we
# treat its owner as dead and steal it back via XCLAIM (crash recovery).
STALE_CLAIM_MS = 60_000


def produce(client: redis.Redis, stream: str, payload: dict[str, Any]) -> str:
    """XADD a JSON-encoded payload onto a stream. Returns the new entry ID."""
    entry_id = client.xadd(stream, {"data": json.dumps(payload)})
    return entry_id.decode() if isinstance(entry_id, bytes) else str(entry_id)


def ensure_group(client: redis.Redis, stream: str, group: str) -> None:
    try:
        client.xgroup_create(stream, group, id="0", mkstream=True)
    except redis.ResponseError as exc:
        if "BUSYGROUP" not in str(exc):
            raise


def _decode(fields: dict[Any, Any]) -> dict[str, Any]:
    raw = fields.get(b"data", fields.get("data"))
    if raw is None:
        raise ValueError(f"stream entry missing 'data' field: {fields!r}")
    if isinstance(raw, bytes):
        raw = raw.decode()
    result: dict[str, Any] = json.loads(raw)
    return result


def reclaim_stale_pending(
    client: redis.Redis, stream: str, group: str, consumer: str
) -> list[tuple[str, dict[str, Any]]]:
    """Steal back entries that were delivered to a now-dead consumer and never
    acked, so a crashed processor/auditor doesn't silently drop work."""
    pending = cast(
        list[dict[str, Any]],
        client.xpending_range(stream, group, min="-", max="+", count=100),
    )
    has_stale = any(int(p["time_since_delivered"]) >= STALE_CLAIM_MS for p in pending)
    if not has_stale:
        return []

    claim_result = cast(
        tuple[Any, list[tuple[Any, dict[Any, Any]]], list[Any]],
        client.xautoclaim(stream, group, consumer, min_idle_time=STALE_CLAIM_MS, start_id="0"),
    )
    _next_cursor, claimed, _deleted = claim_result
    return [
        (entry_id.decode() if isinstance(entry_id, bytes) else str(entry_id), _decode(fields))
        for entry_id, fields in claimed
    ]


def consume(
    client: redis.Redis,
    stream: str,
    group: str,
    consumer: str,
    handler: Callable[[dict[str, Any]], bool],
    block_ms: int = 5_000,
    count: int = 10,
) -> None:
    """Blocking XREADGROUP loop. `handler` returns True to ack, False to leave
    pending for a future reclaim (e.g. transient DB error)."""
    ensure_group(client, stream, group)

    for entry_id, payload in reclaim_stale_pending(client, stream, group, consumer):
        logger.warning("reclaimed stale entry %s from %s", entry_id, stream)
        if handler(payload):
            client.xack(stream, group, entry_id)

    while True:
        response = cast(
            "list[tuple[Any, list[tuple[Any, dict[Any, Any]]]]] | None",
            client.xreadgroup(group, consumer, {stream: ">"}, count=count, block=block_ms),
        )
        if not response:
            continue
        for _stream_name, entries in response:
            for entry_id, fields in entries:
                entry_id_str = entry_id.decode() if isinstance(entry_id, bytes) else str(entry_id)
                payload = _decode(fields)
                if handler(payload):
                    client.xack(stream, group, entry_id_str)
                else:
                    logger.warning(
                        "handler failed for %s, leaving pending for reclaim", entry_id_str
                    )
