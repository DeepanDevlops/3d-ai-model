"""Health report contract served by the API readiness endpoint."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, ConfigDict


class HealthStatus(str, Enum):
    OK = "ok"
    DEGRADED = "degraded"
    DOWN = "down"


class ComponentHealth(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    status: HealthStatus
    detail: str | None = None  # user-safe summary only


class HealthReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: HealthStatus
    version: str
    components: list[ComponentHealth]
