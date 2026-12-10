import os
import time
import uuid

import pytest
from redis import Redis

from image2mesh_common.heartbeat import publish_heartbeat, read_heartbeats, utc_now
from image2mesh_contracts import WorkerHeartbeat, WorkerKind

pytestmark = pytest.mark.integration


@pytest.fixture
def redis_client() -> Redis:
    client = Redis.from_url(os.environ.get("REDIS_URL", "redis://localhost:6379/15"))
    client.ping()
    return client


def test_heartbeat_visible_then_expires(redis_client: Redis) -> None:
    wid = f"test-{uuid.uuid4().hex[:8]}"
    now = utc_now()
    hb = WorkerHeartbeat(
        worker_id=wid, kind=WorkerKind.GEOMETRY, version="t", started_at=now, sent_at=now
    )
    publish_heartbeat(redis_client, hb, ttl_seconds=1)
    assert any(h.worker_id == wid for h in read_heartbeats(redis_client))
    time.sleep(1.5)
    assert all(h.worker_id != wid for h in read_heartbeats(redis_client))


def test_malformed_heartbeat_is_ignored(redis_client: Redis) -> None:
    key = f"image2mesh:worker:geometry:bad-{uuid.uuid4().hex[:8]}"
    redis_client.set(key, "not json", ex=5)
    try:
        assert all(h.worker_id not in key for h in read_heartbeats(redis_client))
    finally:
        redis_client.delete(key)
