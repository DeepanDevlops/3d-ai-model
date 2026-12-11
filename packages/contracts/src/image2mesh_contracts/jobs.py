"""Job contracts between the control plane and the workers (PRD §11, ADR-0004, D-22).

Workers never see the database. They receive a ``JobDispatch`` (job id + stage only) from a
Redis list, then talk to the API's internal endpoints with these bodies:

    claim -> (heartbeat | progress)* -> artifact upload* -> complete | fail

Every call after ``claim`` carries the lease token. A call with a lost or stale lease is
refused, so a worker that was presumed dead cannot overwrite a newer attempt (at-least-once
delivery, idempotent stages).
"""

from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ERROR_CODE_PATTERN = r"^[A-Z][A-Z0-9_]*$"


class JobStatus(str, Enum):
    CREATED = "CREATED"
    INPUT_VALIDATION = "INPUT_VALIDATION"
    QUEUED = "QUEUED"
    INFERENCE_RUNNING = "INFERENCE_RUNNING"
    GEOMETRY_PROCESSING = "GEOMETRY_PROCESSING"
    QUALITY_CHECK = "QUALITY_CHECK"
    EXPORTING = "EXPORTING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    EXPIRED = "EXPIRED"


class WorkStage(str, Enum):
    """The unit a worker claims. Geometry covers GEOMETRY_PROCESSING, QUALITY_CHECK, EXPORTING."""

    INFERENCE = "inference"
    GEOMETRY = "geometry"


class JobDispatch(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    job_id: str = Field(pattern=r"^[0-9a-f-]{36}$")
    stage: WorkStage


def queue_name(stage: WorkStage, model_id: str | None = None) -> str:
    """Redis list for one stage (and, for inference, one engine). Shared by API and workers."""
    if stage is WorkStage.INFERENCE:
        if not model_id:
            raise ValueError("inference queues are per engine")
        return f"image2mesh:queue:inference:{model_id}"
    return "image2mesh:queue:geometry"


class PrintSettings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    longest_dimension_mm: float = Field(ge=1, le=1000)


class InputRef(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    view_role: str | None
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    url: str = Field(description="Short-lived signed download URL")


class ClaimRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stage: WorkStage
    worker_id: str = Field(min_length=1, max_length=100)
    adapters: tuple[str, ...] = ()


class Claim(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_id: str
    stage: WorkStage
    attempt: int = Field(ge=1)
    lease_token: str = Field(min_length=32)
    lease_seconds: int = Field(gt=0)
    model_id: str
    settings: PrintSettings
    inputs: tuple[InputRef, ...] = ()
    raw_mesh_url: str | None = None


class LeaseBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lease_token: str = Field(min_length=32)


class ProgressBody(LeaseBody):
    status: Literal[JobStatus.QUALITY_CHECK, JobStatus.EXPORTING]


class ProvenanceBody(BaseModel):
    """What actually produced the raw mesh (ENG-07). Copied from the adapter, never guessed."""

    model_config = ConfigDict(extra="forbid")

    model_id: str
    model_version: str
    is_mock: bool
    worker_version: str
    # Phase 5 (PB: capture checkpoint hash, repository revision, licence, runtime, VRAM peak,
    # input hash and output checksum). None where an adapter has nothing real to report.
    license_id: str | None = None
    code_revision: str | None = Field(default=None, max_length=100)
    checkpoint_revision: str | None = Field(default=None, max_length=100)
    checkpoint_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    seed: int | None = None
    runtime_seconds: float | None = Field(default=None, ge=0)
    vram_peak_gb: float | None = Field(default=None, ge=0)
    input_sha256: tuple[str, ...] = ()
    raw_mesh_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    raw_vertices: int | None = Field(default=None, ge=0)
    raw_faces: int | None = Field(default=None, ge=0)


class CheckStatus(str, Enum):
    PASS = "pass"  # noqa: S105 - a check outcome, not a password
    WARN = "warn"
    FAIL = "fail"


class QualityCheck(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    code: str = Field(pattern=ERROR_CODE_PATTERN)
    status: CheckStatus
    message: str = Field(min_length=1)
    value: float | int | str | bool | None = None
    limit: float | int | str | bool | None = None


class QualityReport(BaseModel):
    """Strict print gate result (PRD §8.2). Measurements only: no invented quality score."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    gate: str = Field(description="Gate id and version, e.g. print-strict-1")
    passed: bool
    checks: tuple[QualityCheck, ...]
    triangle_count: int = Field(ge=0)
    vertex_count: int = Field(ge=0)
    components: int = Field(ge=0)
    watertight: bool
    winding_consistent: bool
    bounds_mm: tuple[float, float, float]
    repairs: tuple[str, ...] = Field(
        default=(), description="Every change made to the raw mesh, in order"
    )
    units: Literal["mm"] = "mm"
    stl_sha256: str | None = None
    stl_bytes: int | None = None
    geometry_version: str

    def failed_checks(self) -> list[QualityCheck]:
        return [c for c in self.checks if c.status is CheckStatus.FAIL]


class CompleteBody(LeaseBody):
    provenance: ProvenanceBody | None = None  # inference stage
    report: QualityReport | None = None  # geometry stage


class FailBody(LeaseBody):
    code: str = Field(pattern=ERROR_CODE_PATTERN, max_length=64)
    message: str = Field(min_length=1, max_length=500, description="User-safe")
    retryable: bool


class LeaseState(BaseModel):
    """Answer to a heartbeat: the new lease expiry in seconds from now."""

    lease_seconds: int


ArtifactName = Literal["raw_mesh", "print_stl", "preview_glb"]
