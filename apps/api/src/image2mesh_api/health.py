"""Liveness and readiness endpoints.

- live:  the process is up. Touches no dependency.
- ready: PostgreSQL and Redis answer within the timeout. Returns 503 otherwise.
  Worker heartbeats are reported for operators but do not affect API readiness:
  the API can accept requests while no worker is running (jobs simply queue).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Protocol

import psycopg
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from redis import Redis

from image2mesh_api import __version__
from image2mesh_api.config import Settings
from image2mesh_common.heartbeat import read_heartbeats
from image2mesh_contracts import (
    ComponentHealth,
    HealthReport,
    HealthStatus,
    WorkerHeartbeat,
    WorkerKind,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/health", tags=["health"])


class DependencyProbes(Protocol):
    def check_database(self) -> None: ...
    def check_redis(self) -> None: ...
    def worker_kinds_alive(self) -> set[WorkerKind]: ...
    def inference_workers(self) -> list[WorkerHeartbeat]: ...


@dataclass(frozen=True)
class LiveProbes:
    settings: Settings

    def check_database(self) -> None:
        with psycopg.connect(
            self.settings.database_url.get_secret_value(),
            connect_timeout=max(1, int(self.settings.dependency_timeout_seconds)),
        ) as conn:
            conn.execute("SELECT 1")

    def _redis(self) -> Redis:
        return Redis.from_url(
            self.settings.redis_url.get_secret_value(),
            socket_timeout=self.settings.dependency_timeout_seconds,
            socket_connect_timeout=self.settings.dependency_timeout_seconds,
        )

    def check_redis(self) -> None:
        client = self._redis()
        try:
            client.ping()
        finally:
            client.close()

    def worker_kinds_alive(self) -> set[WorkerKind]:
        client = self._redis()
        try:
            return {hb.kind for hb in read_heartbeats(client)}
        finally:
            client.close()

    def inference_workers(self) -> list[WorkerHeartbeat]:
        client = self._redis()
        try:
            return [hb for hb in read_heartbeats(client) if hb.kind is WorkerKind.INFERENCE]
        finally:
            client.close()


def get_probes(request: Request) -> DependencyProbes:
    probes: DependencyProbes = request.app.state.probes
    return probes


ProbesDep = Annotated[DependencyProbes, Depends(get_probes)]


@router.get("/live", response_model=HealthReport)
async def live() -> HealthReport:
    return HealthReport(status=HealthStatus.OK, version=__version__, components=[])


async def _check(name: str, fn: Callable[[], None]) -> ComponentHealth:
    try:
        await asyncio.to_thread(fn)
    except Exception:  # dependency failures of any kind mean "down"
        logger.warning(
            "dependency check failed", extra={"context": {"component": name}}, exc_info=True
        )
        return ComponentHealth(name=name, status=HealthStatus.DOWN, detail="unreachable")
    return ComponentHealth(name=name, status=HealthStatus.OK)


@router.get(
    "/ready",
    response_model=HealthReport,
    responses={503: {"model": HealthReport, "description": "A required dependency is down"}},
)
async def ready(probes: ProbesDep) -> JSONResponse:
    db, cache = await asyncio.gather(
        _check("postgres", probes.check_database), _check("redis", probes.check_redis)
    )
    components = [db, cache]
    if cache.status is HealthStatus.OK:
        try:
            alive = await asyncio.to_thread(probes.worker_kinds_alive)
        except Exception:
            logger.warning("worker heartbeat read failed", exc_info=True)
            alive = set()
        for kind in WorkerKind:
            components.append(
                ComponentHealth(
                    name=f"worker:{kind.value}",
                    status=HealthStatus.OK if kind in alive else HealthStatus.DEGRADED,
                    detail=None if kind in alive else "no live heartbeat",
                )
            )
    required_ok = db.status is HealthStatus.OK and cache.status is HealthStatus.OK
    degraded = any(c.status is not HealthStatus.OK for c in components)
    overall = (
        HealthStatus.DOWN
        if not required_ok
        else HealthStatus.DEGRADED
        if degraded
        else HealthStatus.OK
    )
    report = HealthReport(status=overall, version=__version__, components=components)
    return JSONResponse(
        status_code=200 if required_ok else 503, content=report.model_dump(mode="json")
    )
