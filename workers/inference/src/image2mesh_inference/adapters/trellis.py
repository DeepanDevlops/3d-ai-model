"""TRELLIS-image-large adapter (ADR-0011, D-54), geometry only.

The adapter is pure Python and testable on any machine: everything that needs CUDA lives
behind ``TrellisRuntime`` (``trellis_runtime.py`` is the real one, loaded only in the GPU
environment). It asks TRELLIS for its mesh output only, validates it, and maps known failures
(GPU out of memory, no GPU, broken output) to stable codes.

Single image only (POL-03): TRELLIS's multi-image mode is a tuning-free experiment and is
not offered.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Protocol

from image2mesh_contracts import AdapterMetadata
from image2mesh_contracts.engines import TRELLIS_IMAGE_LARGE
from image2mesh_inference.adapters.base import (
    AdapterFailure,
    GenerationRequest,
    RawMesh,
    Rejection,
    ResourceEstimate,
    RunInfo,
)

MAX_VERTICES = 5_000_000
MAX_FACES = 10_000_000
MAX_STEPS = 100


@dataclass(frozen=True)
class RuntimeMesh:
    vertices: list[tuple[float, float, float]]
    faces: list[tuple[int, int, int]]


@dataclass(frozen=True)
class RuntimeResult:
    mesh: RuntimeMesh
    vram_peak_gb: float | None


class GpuOutOfMemory(Exception):  # noqa: N818 - signal from the runtime, not an API error
    pass


class GpuUnavailable(Exception):  # noqa: N818 - signal from the runtime
    pass


class TrellisRuntime(Protocol):
    code_revision: str
    checkpoint_revision: str
    checkpoint_sha256: str | None

    def run(self, image_path: str, seed: int, steps: int | None = None) -> RuntimeResult: ...


def _check(mesh: RuntimeMesh) -> None:
    n, f = len(mesh.vertices), len(mesh.faces)
    if n == 0 or f == 0:
        raise AdapterFailure(
            "RAW_OUTPUT_INVALID",
            "The model returned an empty mesh for this image.",
            retryable=False,
        )
    if n > MAX_VERTICES or f > MAX_FACES:
        raise AdapterFailure(
            "RAW_OUTPUT_INVALID",
            "The model returned a mesh above the size limits.",
            retryable=False,
        )
    if not all(math.isfinite(c) for v in mesh.vertices for c in v):
        raise AdapterFailure(
            "RAW_OUTPUT_INVALID",
            "The model returned coordinates that are not numbers.",
            retryable=False,
        )
    if any(len(face) != 3 or not all(0 <= i < n for i in face) for face in mesh.faces):
        raise AdapterFailure(
            "RAW_OUTPUT_INVALID",
            "The model returned triangles that point at missing vertices.",
            retryable=False,
        )


class TrellisImageAdapter:
    MODEL_ID = TRELLIS_IMAGE_LARGE.model_id

    def __init__(self, runtime: TrellisRuntime, *, steps: int | None = None) -> None:
        """``steps``: sampling steps for both TRELLIS stages; None keeps the checkpoint's
        default (what the app uses). More steps cost time and often give cleaner shapes."""
        if steps is not None and not 1 <= steps <= MAX_STEPS:
            msg = f"steps must be between 1 and {MAX_STEPS}"
            raise ValueError(msg)
        self._runtime = runtime
        self._steps = steps
        self._last: RunInfo | None = None

    def metadata(self) -> AdapterMetadata:
        return TRELLIS_IMAGE_LARGE.metadata

    def validate_capabilities(self, request: GenerationRequest) -> Rejection | None:
        if len(request.images) == 0:
            return Rejection("NO_INPUT", "At least one image is required.")
        if len(request.images) > 1:
            return Rejection(
                "TOO_MANY_VIEWS",
                "TRELLIS is used here as a single-image model; it is not multi-view.",
            )
        return None

    def estimate_resources(self, request: GenerationRequest) -> ResourceEstimate:
        return ResourceEstimate(
            min_vram_gb=TRELLIS_IMAGE_LARGE.metadata.min_vram_gb, cpu_only_ok=False
        )

    def generate(self, request: GenerationRequest) -> object:
        rejection = self.validate_capabilities(request)
        if rejection is not None:
            raise AdapterFailure("ADAPTER_REJECTED", rejection.message, retryable=False)
        try:
            result = self._runtime.run(request.images[0].local_path, request.seed, self._steps)
        except GpuOutOfMemory:
            raise AdapterFailure(
                "GPU_OUT_OF_MEMORY",
                "The GPU ran out of memory for this image. Try a simpler image.",
                retryable=False,
            ) from None
        except GpuUnavailable:
            raise AdapterFailure(
                "GPU_UNAVAILABLE", "The GPU is not available on this worker.", retryable=True
            ) from None
        self._last = RunInfo(
            seed=request.seed,
            sampler_steps=self._steps,
            vram_peak_gb=result.vram_peak_gb,
            code_revision=self._runtime.code_revision,
            checkpoint_revision=self._runtime.checkpoint_revision,
            checkpoint_sha256=self._runtime.checkpoint_sha256,
        )
        return result

    def normalize_output(self, raw: object) -> RawMesh:
        if not isinstance(raw, RuntimeResult):
            raise AdapterFailure("RAW_OUTPUT_INVALID", "Unexpected model output.", retryable=False)
        _check(raw.mesh)
        # Kept exactly as TRELLIS produced it (model units, no repair): GEO-01.
        return RawMesh(vertices=tuple(raw.mesh.vertices), faces=tuple(raw.mesh.faces))

    def last_run_info(self) -> RunInfo | None:
        return self._last
