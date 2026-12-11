"""Inference worker entry point.

    image2mesh-inference            # run: take jobs and heartbeat until SIGTERM/SIGINT
    image2mesh-inference --check    # verify config + Redis, then exit 0/1

The worker holds no database credentials (SEC-04, D-22).
"""

from __future__ import annotations

import argparse
import logging
import sys
import threading
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from redis import Redis

from image2mesh_common.dev_credentials import DEV_INFERENCE_WORKER_TOKEN, check_worker_token
from image2mesh_common.heartbeat import utc_now
from image2mesh_common.job_client import JobApi, WorkerConfig, run_job_loop, urllib_transport
from image2mesh_common.logging import configure_logging
from image2mesh_common.worker_runtime import (
    HeartbeatTiming,
    WorkerIdentity,
    default_worker_id,
    install_stop_signals,
    run_with_heartbeat,
)
from image2mesh_contracts import WorkerKind, WorkStage, queue_name
from image2mesh_inference import __version__
from image2mesh_inference.jobs import make_handler
from image2mesh_inference.registry import build_adapters, check_vram

logger = logging.getLogger(__name__)


class InferenceSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="", extra="ignore")

    app_env: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"
    redis_url: SecretStr
    worker_id: str = Field(default_factory=default_worker_id)
    enabled_adapters: list[str] = Field(default_factory=lambda: ["mock-cube"])
    # GPU memory (GB) this worker can give one job; unset means CPU only. Declared by the
    # operator, advertised in heartbeats, and used by the router's capacity check.
    worker_gpu_vram_gb: float | None = Field(default=None, ge=0)
    heartbeat_interval_seconds: float = Field(default=5, gt=0)
    heartbeat_ttl_seconds: int = Field(default=15, gt=0)
    # Internal jobs API (D-49): this worker kind's own bearer token, never a DB credential.
    api_internal_url: str = "http://127.0.0.1:8000"
    inference_worker_token: SecretStr = SecretStr(DEV_INFERENCE_WORKER_TOKEN)
    api_timeout_seconds: float = Field(default=30, gt=0)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="image2mesh-inference")
    parser.add_argument("--check", action="store_true", help="verify config and Redis, then exit")
    args = parser.parse_args(argv)

    settings = InferenceSettings()
    configure_logging("inference-worker", settings.log_level)
    check_worker_token(settings.app_env, settings.inference_worker_token.get_secret_value())
    adapters = build_adapters(settings.app_env, settings.enabled_adapters)
    check_vram(adapters, settings.worker_gpu_vram_gb)
    client = Redis.from_url(settings.redis_url.get_secret_value(), socket_connect_timeout=3)
    client.ping()
    logger.info(
        "inference worker ready",
        extra={"context": {"worker_id": settings.worker_id, "adapters": sorted(adapters)}},
    )
    if args.check:
        return 0

    stop = threading.Event()
    install_stop_signals(stop)
    identity = WorkerIdentity(
        worker_id=settings.worker_id,
        kind=WorkerKind.INFERENCE,
        version=__version__,
        started_at=utc_now(),
        adapters=tuple(sorted(adapters)),
        gpu_vram_gb=settings.worker_gpu_vram_gb,
    )
    timing = HeartbeatTiming(settings.heartbeat_interval_seconds, settings.heartbeat_ttl_seconds)
    api = JobApi(
        settings.api_internal_url,
        settings.inference_worker_token.get_secret_value(),
        urllib_transport(settings.api_timeout_seconds),
    )
    config = WorkerConfig(WorkStage.INFERENCE, settings.worker_id, tuple(sorted(adapters)))
    queues = [queue_name(WorkStage.INFERENCE, m) for m in sorted(adapters)]
    handler = make_handler(adapters)
    run_with_heartbeat(
        client,
        identity,
        timing,
        stop,
        lambda: run_job_loop(client, queues, api, config, handler, stop),
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
