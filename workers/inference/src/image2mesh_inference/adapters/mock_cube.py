"""DEVELOPMENT/TEST ONLY mock adapter (POL-04).

Returns the same closed unit cube for any valid single-image request. It performs no
AI inference and must never be offered to customers; the registry refuses it when
APP_ENV=production.
"""

from __future__ import annotations

from image2mesh_contracts import (
    AdapterMetadata,
    CapabilityStatus,
    CommercialEligibility,
    InputMode,
)
from image2mesh_inference.adapters.base import (
    GenerationRequest,
    RawMesh,
    Rejection,
    ResourceEstimate,
)

_VERTICES: tuple[tuple[float, float, float], ...] = (
    (0, 0, 0),
    (1, 0, 0),
    (1, 1, 0),
    (0, 1, 0),
    (0, 0, 1),
    (1, 0, 1),
    (1, 1, 1),
    (0, 1, 1),
)
# Outward-facing, consistently wound triangles (2 per face).
_FACES: tuple[tuple[int, int, int], ...] = (
    (0, 2, 1),
    (0, 3, 2),  # bottom (z=0)
    (4, 5, 6),
    (4, 6, 7),  # top (z=1)
    (0, 1, 5),
    (0, 5, 4),  # y=0
    (2, 3, 7),
    (2, 7, 6),  # y=1
    (1, 2, 6),
    (1, 6, 5),  # x=1
    (3, 0, 4),
    (3, 4, 7),  # x=0
)


class MockCubeAdapter:
    MODEL_ID = "mock-cube"

    def metadata(self) -> AdapterMetadata:
        return AdapterMetadata(
            model_id=self.MODEL_ID,
            version="1",
            is_mock=True,
            input_modes=(InputMode.SINGLE_IMAGE,),
            max_views=1,
            capability_status=CapabilityStatus.VERIFIED,
            license_id="internal-test-fixture",
            commercial_eligibility=CommercialEligibility.NOT_APPLICABLE,
            min_vram_gb=0,
            output_types=("mesh",),
            known_limitations=("Not AI. Always returns a unit cube. Development and tests only.",),
        )

    def validate_capabilities(self, request: GenerationRequest) -> Rejection | None:
        if len(request.images) == 0:
            return Rejection("NO_INPUT", "At least one image is required.")
        if len(request.images) > 1:
            return Rejection(
                "TOO_MANY_VIEWS", "This engine accepts a single image and is not multi-view."
            )
        return None

    def estimate_resources(self, request: GenerationRequest) -> ResourceEstimate:
        return ResourceEstimate(min_vram_gb=0, cpu_only_ok=True)

    def generate(self, request: GenerationRequest) -> object:
        rejection = self.validate_capabilities(request)
        if rejection is not None:
            msg = f"{rejection.code}: {rejection.message}"
            raise ValueError(msg)
        return (_VERTICES, _FACES)

    def normalize_output(self, raw: object) -> RawMesh:
        if not (isinstance(raw, tuple) and len(raw) == 2):
            msg = "unexpected mock output"
            raise TypeError(msg)
        vertices, faces = raw
        return RawMesh(vertices=vertices, faces=faces)
