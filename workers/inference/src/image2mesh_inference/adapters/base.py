"""Adapter contract (ADR-0005, ENG-01).

validate_capabilities -> estimate_resources -> generate -> normalize_output, plus metadata.
An adapter must reject inputs it cannot genuinely use (POL-03): for example a
single-image model given several views returns a rejection, never a silent pick.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from image2mesh_contracts import AdapterMetadata

VIEW_ROLES = frozenset({"front", "back", "left", "right", "top", "bottom"})


@dataclass(frozen=True)
class InputImage:
    view_role: str | None  # None for a single unlabelled image
    sha256: str  # content hash of the canonical image, recorded for provenance (ENG-07)
    local_path: str

    def __post_init__(self) -> None:
        if self.view_role is not None and self.view_role not in VIEW_ROLES:
            msg = f"unknown view role: {self.view_role!r}"
            raise ValueError(msg)


@dataclass(frozen=True)
class GenerationRequest:
    images: tuple[InputImage, ...]
    seed: int = 0


@dataclass(frozen=True)
class Rejection:
    code: str  # stable code, e.g. TOO_MANY_VIEWS
    message: str


@dataclass(frozen=True)
class ResourceEstimate:
    min_vram_gb: float
    cpu_only_ok: bool


@dataclass(frozen=True)
class RawMesh:
    """Triangle mesh in model space. Units are model-defined until geometry normalizes them."""

    vertices: tuple[tuple[float, float, float], ...]
    faces: tuple[tuple[int, int, int], ...]

    def __post_init__(self) -> None:
        n = len(self.vertices)
        if n == 0 or not self.faces:
            msg = "mesh must have vertices and faces"
            raise ValueError(msg)
        if any(not 0 <= i < n for face in self.faces for i in face):
            msg = "face index out of range"
            raise ValueError(msg)


class ReconstructionAdapter(Protocol):
    def metadata(self) -> AdapterMetadata: ...
    def validate_capabilities(self, request: GenerationRequest) -> Rejection | None: ...
    def estimate_resources(self, request: GenerationRequest) -> ResourceEstimate: ...
    def generate(self, request: GenerationRequest) -> object: ...
    def normalize_output(self, raw: object) -> RawMesh: ...


class AdapterFailure(RuntimeError):  # noqa: N818 - a reported outcome, mapped to a job failure code
    """A model run that failed in a known way. ``code`` becomes the job's failure code; the
    message is shown to users, so it never carries stack traces or paths."""

    def __init__(self, code: str, message: str, *, retryable: bool) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
        self.retryable = retryable


@dataclass(frozen=True)
class RunInfo:
    """What one generate() call measured. Mocks measure nothing on a GPU."""

    seed: int
    vram_peak_gb: float | None = None
    code_revision: str | None = None
    checkpoint_revision: str | None = None
    checkpoint_sha256: str | None = None
    sampler_steps: int | None = None  # None: the model's own default


@runtime_checkable
class ReportsRunInfo(Protocol):
    def last_run_info(self) -> RunInfo | None: ...
