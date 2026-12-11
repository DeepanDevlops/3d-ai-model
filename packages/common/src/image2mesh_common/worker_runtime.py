"""Shared worker process skeleton: heartbeat in a background thread while the job loop
(``job_client.run_job_loop``) runs, until asked to stop."""

from __future__ import annotations

import logging
import os
import signal
import socket
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from types import FrameType

from redis import Redis

from image2mesh_common.heartbeat import publish_heartbeat, utc_now
from image2mesh_contracts import WorkerHeartbeat, WorkerKind
from image2mesh_contracts.worker import heartbeat_key

logger = logging.getLogger(__name__)


def default_worker_id() -> str:
    return f"{socket.gethostname()}-{os.getpid()}"


@dataclass(frozen=True)
class WorkerIdentity:
    worker_id: str
    kind: WorkerKind
    version: str
    started_at: datetime
    adapters: tuple[str, ...] = ()
    gpu_vram_gb: float | None = None

    def heartbeat(self) -> WorkerHeartbeat:
        return WorkerHeartbeat(
            worker_id=self.worker_id,
            kind=self.kind,
            version=self.version,
            started_at=self.started_at,
            sent_at=utc_now(),
            adapters=self.adapters,
            gpu_vram_gb=self.gpu_vram_gb,
        )


@dataclass(frozen=True)
class HeartbeatTiming:
    interval_seconds: float
    ttl_seconds: int

    def __post_init__(self) -> None:
        if self.interval_seconds <= 0:
            msg = "heartbeat interval must be positive"
            raise ValueError(msg)
        if self.ttl_seconds <= self.interval_seconds:
            msg = "heartbeat TTL must exceed the interval, or live workers would flap"
            raise ValueError(msg)


def run_heartbeat_loop(
    client: Redis,
    identity: WorkerIdentity,
    timing: HeartbeatTiming,
    stop: threading.Event,
    on_beat: Callable[[], None] | None = None,
) -> None:
    while not stop.is_set():
        try:
            publish_heartbeat(client, identity.heartbeat(), timing.ttl_seconds)
        except Exception:  # keep running through transient Redis outages
            logger.warning("heartbeat publish failed", exc_info=True)
        if on_beat is not None:
            on_beat()
        stop.wait(timing.interval_seconds)
    try:
        client.delete(heartbeat_key(identity.kind, identity.worker_id))
    except Exception:  # the key expires by TTL anyway
        logger.warning("heartbeat cleanup failed", exc_info=True)
    logger.info("worker stopped", extra={"context": {"worker_id": identity.worker_id}})


def install_stop_signals(stop: threading.Event) -> None:
    def _handler(signum: int, _frame: FrameType | None) -> None:
        logger.info("stop signal received", extra={"context": {"signal": signum}})
        stop.set()

    signal.signal(signal.SIGTERM, _handler)
    signal.signal(signal.SIGINT, _handler)


def run_with_heartbeat(
    client: Redis,
    identity: WorkerIdentity,
    timing: HeartbeatTiming,
    stop: threading.Event,
    work: Callable[[], None],
) -> None:
    beat = threading.Thread(
        target=run_heartbeat_loop, args=(client, identity, timing, stop), daemon=True
    )
    beat.start()
    try:
        work()
    finally:
        stop.set()
        beat.join(timeout=10)
