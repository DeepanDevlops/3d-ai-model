"""Worker liveness contract. Workers publish heartbeats to Redis; the API reads them.

Workers deliberately have no database credentials (SEC-04, D-22).
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field


class WorkerKind(str, Enum):
    INFERENCE = "inference"
    GEOMETRY = "geometry"


class WorkerHeartbeat(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    worker_id: str = Field(min_length=1)
    kind: WorkerKind
    version: str
    started_at: datetime
    sent_at: datetime
    adapters: tuple[str, ...] = ()  # model_ids the worker can serve (inference only)
    # GPU memory the worker can give one job, as configured on the worker. None = CPU only.
    gpu_vram_gb: float | None = Field(default=None, ge=0)


def heartbeat_key(kind: WorkerKind, worker_id: str) -> str:
    """Redis key for one worker's heartbeat. Kept here so both sides agree."""
    return f"image2mesh:worker:{kind.value}:{worker_id}"


HEARTBEAT_KEY_PATTERN = "image2mesh:worker:*"
