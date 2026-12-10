import os
import threading
import uuid
from datetime import datetime, timezone

import pytest
from redis import Redis

from image2mesh_common.heartbeat import read_heartbeats
from image2mesh_common.worker_runtime import HeartbeatTiming, WorkerIdentity, run_heartbeat_loop
from image2mesh_contracts import WorkerKind

pytestmark = pytest.mark.integration


def test_loop_publishes_then_cleans_up_on_stop() -> None:
    client = Redis.from_url(os.environ.get("REDIS_URL", "redis://localhost:6379/15"))
    ident = WorkerIdentity(
        worker_id=f"loop-{uuid.uuid4().hex[:8]}",
        kind=WorkerKind.INFERENCE,
        version="t",
        started_at=datetime.now(timezone.utc),
        adapters=("mock-cube",),
    )
    stop = threading.Event()
    beats: list[int] = []

    def on_beat() -> None:
        beats.append(1)
        seen = [h for h in read_heartbeats(client) if h.worker_id == ident.worker_id]
        assert seen and seen[0].adapters == ("mock-cube",)
        stop.set()

    run_heartbeat_loop(client, ident, HeartbeatTiming(0.1, 5), stop, on_beat=on_beat)
    assert beats == [1]
    assert all(h.worker_id != ident.worker_id for h in read_heartbeats(client))


def test_ttl_must_exceed_interval() -> None:
    with pytest.raises(ValueError, match="TTL"):
        HeartbeatTiming(5, 5)
    with pytest.raises(ValueError, match="positive"):
        HeartbeatTiming(0, 5)
