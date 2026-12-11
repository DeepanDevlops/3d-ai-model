"""Request and response bodies for /api/v1 jobs routes."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from image2mesh_contracts import JobStatus, PrintSettings, Purpose, QualityReport, Structure


class CreateJobRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    purpose: Purpose = Purpose.PRINT_3D
    structure: Structure = Structure.SINGLE_MESH
    preferred_model_id: str | None = Field(default=None, max_length=100)
    settings: PrintSettings


class JobEventOut(BaseModel):
    seq: int
    at: datetime
    from_status: JobStatus | None
    to_status: JobStatus
    stage: str | None
    attempt: int | None
    code: str | None


class JobErrorOut(BaseModel):
    code: str
    message: str
    retryable: bool


class JobOut(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    status: JobStatus
    stage: str | None
    purpose: Purpose
    structure: Structure
    settings: PrintSettings
    model_id: str
    model_version: str | None = Field(description="Reported by the worker that ran it")
    is_mock: bool = Field(description="True when a test/development mock produced the mesh")
    route_warnings: list[dict[str, Any]]
    stage_attempts: int
    max_attempts: int
    retry_count: int
    retry_at: datetime | None = Field(description="When the next automatic attempt may start")
    error: JobErrorOut | None
    dead_lettered: bool
    can_cancel: bool
    can_retry: bool
    created_at: datetime
    updated_at: datetime
    finished_at: datetime | None
    events: list[JobEventOut] = Field(default_factory=list)


class JobListOut(BaseModel):
    items: list[JobOut]


class JobResultOut(BaseModel):
    job_id: uuid.UUID
    status: JobStatus
    report: QualityReport | None
    preview_glb_url: str | None
    print_stl_url: str | None
    print_stl_bytes: int | None
    print_stl_sha256: str | None
    is_mock: bool
    model_id: str
    model_version: str | None
    provenance: dict[str, Any] | None = Field(
        description="What really ran: revisions, checkpoint hash, licence, seed, runtime, "
        "VRAM peak, input and raw-output hashes. Values the worker could not measure are null."
    )
    notes: list[str]
