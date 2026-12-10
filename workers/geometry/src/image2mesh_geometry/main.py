"""Geometry worker entry point.

    image2mesh-geometry            # run: heartbeat until SIGTERM/SIGINT
    image2mesh-geometry --check    # verify config, Redis and the trimesh toolchain, then exit

The worker holds no database credentials (SEC-04, D-22).
"""

from __future__ import annotations

import argparse
import logging
import sys
import threading
from typing import Literal

import trimesh
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from redis import Redis

from image2mesh_common.heartbeat import utc_now
from image2mesh_common.logging import configure_logging
from image2mesh_common.worker_runtime import (
    HeartbeatTiming,
    WorkerIdentity,
    default_worker_id,
    install_stop_signals,
    run_heartbeat_loop,
)
from image2mesh_contracts import WorkerKind
from image2mesh_geometry import __version__
from image2mesh_geometry.inspection import inspect_mesh

logger = logging.getLogger(__name__)


class GeometrySettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="", extra="ignore")

    app_env: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"
    redis_url: SecretStr
    worker_id: str = Field(default_factory=default_worker_id)
    heartbeat_interval_seconds: float = Field(default=5, gt=0)
    heartbeat_ttl_seconds: int = Field(default=15, gt=0)


def self_test() -> None:
    """Fail fast if the geometry toolchain is broken on this machine."""
    report = inspect_mesh(trimesh.creation.box(extents=(1, 1, 1)))
    if not (report.is_watertight and report.triangle_count == 12):
        msg = "trimesh self-test failed"
        raise RuntimeError(msg)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="image2mesh-geometry")
    parser.add_argument(
        "--check", action="store_true", help="verify toolchain and Redis, then exit"
    )
    args = parser.parse_args(argv)

    settings = GeometrySettings()
    configure_logging("geometry-worker", settings.log_level)
    self_test()
    client = Redis.from_url(settings.redis_url.get_secret_value(), socket_connect_timeout=3)
    client.ping()
    logger.info(
        "geometry worker ready",
        extra={"context": {"worker_id": settings.worker_id, "trimesh": trimesh.__version__}},
    )
    if args.check:
        return 0

    stop = threading.Event()
    install_stop_signals(stop)
    identity = WorkerIdentity(
        worker_id=settings.worker_id,
        kind=WorkerKind.GEOMETRY,
        version=__version__,
        started_at=utc_now(),
    )
    timing = HeartbeatTiming(settings.heartbeat_interval_seconds, settings.heartbeat_ttl_seconds)
    run_heartbeat_loop(client, identity, timing, stop)
    return 0


if __name__ == "__main__":
    sys.exit(main())
