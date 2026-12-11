"""Adapter contract (ADR-0005, ENG-01).

validate_capabilities -> estimate_resources -> generate -> normalize_output, plus metadata.
An adapter must reject inputs it cannot genuinely use (POL-03): for example a
single-image model given several views returns a rejection, never a silent pick.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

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
