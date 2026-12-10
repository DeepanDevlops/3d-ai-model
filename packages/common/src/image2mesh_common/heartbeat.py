"""Worker heartbeat publishing and reading over Redis.

A heartbeat is a JSON value with a TTL. When a worker stops, its key expires, so the
API never reports a dead worker as alive. This is liveness only; job leases (JOB-03)
live in PostgreSQL and arrive in Phase 4B.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timezone

from pydantic import ValidationError
from redis import Redis

from image2mesh_contracts import WorkerHeartbeat
from image2mesh_contracts.worker import HEARTBEAT_KEY_PATTERN, heartbeat_key


def publish_heartbeat(client: Redis, heartbeat: WorkerHeartbeat, ttl_seconds: int) -> None:
    if ttl_seconds <= 0:
        msg = "ttl_seconds must be positive"
        raise ValueError(msg)
    client.set(
        heartbeat_key(heartbeat.kind, heartbeat.worker_id),
        heartbeat.model_dump_json(),
        ex=ttl_seconds,
    )


def read_heartbeats(client: Redis) -> Iterator[WorkerHeartbeat]:
    """Yield valid heartbeats. Malformed values are skipped, not trusted."""
    for key in client.scan_iter(match=HEARTBEAT_KEY_PATTERN, count=100):
        raw = client.get(key)
        if raw is None:  # expired between SCAN and GET
            continue
        try:
            yield WorkerHeartbeat.model_validate_json(raw)
        except ValidationError:
            continue


def utc_now() -> datetime:
    return datetime.now(timezone.utc)
