"""Engine catalogue: what each reconstruction adapter really accepts (ADR-0005, PB Phase 4).

This is the single source for an adapter's *code-owned* facts. The inference worker's
adapters return ``spec.metadata`` from here, and the control plane copies the same facts
into its ``engines`` table (``engine_registry.service.sync_catalog``). So the router cannot
believe something about an adapter that the adapter does not declare.

Code-owned (changed only by a reviewed code change): model id, version, mock flag, input
modes, max views, accepted view roles, output types, licence id, adapter key.

Admin-owned (seeded from ``defaults`` once, then edited through the audited admin API):
enabled, commercial eligibility, capability status, purposes, structures, categories,
VRAM, runtime estimate, minimum input resolution, benchmark results.

Adding an engine follows the onboarding checklist in docs/AI_ENGINE_REGISTRY.md. A catalogue
entry is not an approval: every engine starts disabled.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from image2mesh_contracts.adapter import (
    AdapterMetadata,
    CapabilityStatus,
    CommercialEligibility,
    InputMode,
)
from image2mesh_contracts.profiles import ANY_CATEGORY, Purpose, Structure

ViewRole = Literal["front", "back", "left", "right", "top", "bottom"]


class EngineDefaults(BaseModel):
    """Initial values of the admin-owned fields. Never overwrite a row that already exists."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    purposes: tuple[Purpose, ...] = ()
    structures: tuple[Structure, ...] = ()
    categories: tuple[str, ...] = (ANY_CATEGORY,)
    est_runtime_seconds: tuple[int, int] | None = Field(
        default=None, description="Measured (min, max) wall time. None until measured."
    )
    min_input_short_side_px: int | None = Field(default=None, ge=1)


class EngineSpec(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    metadata: AdapterMetadata
    adapter: str = Field(pattern=r"^[a-z][a-z0-9_]*$", description="Worker adapter key")
    implemented: bool = Field(description="An adapter for it exists in the inference worker")
    accepted_view_roles: tuple[ViewRole, ...] = Field(
        default=(), description="Multi-view only: the view roles the model consumes"
    )
    defaults: EngineDefaults = EngineDefaults()

    @property
    def model_id(self) -> str:
        return self.metadata.model_id

    @model_validator(mode="after")
    def _check(self) -> EngineSpec:
        multi = InputMode.MULTI_VIEW in self.metadata.input_modes
        if multi and len(self.accepted_view_roles) < 2:
            raise ValueError("a multi-view engine must list at least two accepted view roles")
        if not multi and self.accepted_view_roles:
            raise ValueError("accepted_view_roles applies to multi-view engines only")
        if len(set(self.accepted_view_roles)) != len(self.accepted_view_roles):
            raise ValueError("accepted_view_roles must not repeat")
        return self


MOCK_CUBE = EngineSpec(
    metadata=AdapterMetadata(
        model_id="mock-cube",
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
    ),
    adapter="mock_cube",
    implemented=True,
    defaults=EngineDefaults(
        purposes=(Purpose.PRINT_3D,), structures=(Structure.SINGLE_MESH,), categories=("any",)
    ),
)

# ADR-0011, D-54. Pinned sources for the TRELLIS adapter (Phase 5). The GPU environment
# checks out exactly these revisions; a change here is a reviewed code change that disables
# the engine until it is re-approved.
TRELLIS_CODE_REPO = "https://github.com/microsoft/TRELLIS.git"
TRELLIS_CODE_REVISION = "193e0502b5cb3eb5997ec457d5340e95d09b158e"  # main, 2026-10-27
TRELLIS_CHECKPOINT_REPO = "microsoft/TRELLIS-image-large"
TRELLIS_CHECKPOINT_REVISION = "25e0d31ffbebe4b5a97464dd851910efc3002d96"  # HF, 2024-12-06

# Geometry-only integration (D-54): the adapter asks TRELLIS for its mesh output only and
# never loads the GLB/texture or Gaussian rendering code, whose dependencies (nvdiffrast,
# diffoctreerast, diff-gaussian-rasterization) are licensed for non-commercial use only.
TRELLIS_IMAGE_LARGE = EngineSpec(
    metadata=AdapterMetadata(
        model_id="trellis-image-large",
        version=TRELLIS_CHECKPOINT_REVISION[:12],
        is_mock=False,
        input_modes=(InputMode.SINGLE_IMAGE,),
        max_views=1,
        capability_status=CapabilityStatus.EXPERIMENTAL,
        license_id="MIT",
        commercial_eligibility=CommercialEligibility.PENDING_LEGAL,
        min_vram_gb=16,
        output_types=("mesh",),
        known_limitations=(
            "Not yet run on a GPU by this project: VRAM, runtime and quality are unmeasured.",
            "Mesh output only. TRELLIS's GLB/texture export and Gaussian rendering are not used "
            "because their dependencies forbid commercial use.",
            "Commercial use pending: the FlexiCubes fork, rembg's u2net weights and DINOv2 "
            "(fetched at runtime) still need licence confirmation.",
            "Hidden sides are invented by the model; geometry is not a measurement.",
            "Multi-image mode is a tuning-free experiment and is not registered as multi-view.",
        ),
    ),
    adapter="trellis_image",
    implemented=True,
    defaults=EngineDefaults(
        purposes=(Purpose.PRINT_3D,), structures=(Structure.SINGLE_MESH,), categories=("any",)
    ),
)

ENGINE_CATALOG: tuple[EngineSpec, ...] = (MOCK_CUBE, TRELLIS_IMAGE_LARGE)


def catalog_by_id() -> dict[str, EngineSpec]:
    specs = {spec.model_id: spec for spec in ENGINE_CATALOG}
    if len(specs) != len(ENGINE_CATALOG):
        raise ValueError("duplicate model_id in ENGINE_CATALOG")
    return specs
