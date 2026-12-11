"""/api/v1/admin/engines: platform admins only (D-12, D-43). Every change is audited."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Path, Request

from image2mesh_api.config import Settings
from image2mesh_api.db import UowDep
from image2mesh_api.modules.engine_registry import service
from image2mesh_api.modules.engine_registry.models import Engine
from image2mesh_api.modules.engine_registry.schemas import EngineOut, EngineUpdate
from image2mesh_api.modules.identity.deps import PlatformAdmin

router = APIRouter(prefix="/api/v1/admin/engines", tags=["admin"])

ModelId = Annotated[str, Path(min_length=1, max_length=100, pattern=r"^[a-z0-9][a-z0-9.\-]*$")]


def to_out(e: Engine) -> EngineOut:
    runtime = (
        (e.est_runtime_min_s, e.est_runtime_max_s)
        if e.est_runtime_min_s is not None and e.est_runtime_max_s is not None
        else None
    )
    return EngineOut.model_validate(
        {
            "model_id": e.model_id,
            "version": e.version,
            "adapter": e.adapter,
            "implemented": e.implemented,
            "is_mock": e.is_mock,
            "in_catalog": e.in_catalog,
            "input_modes": e.input_modes,
            "max_views": e.max_views,
            "accepted_view_roles": e.accepted_view_roles,
            "output_types": e.output_types,
            "license_id": e.license_id,
            "enabled": e.enabled,
            "commercial_eligibility": e.commercial_eligibility,
            "capability_status": e.capability_status,
            "purposes": e.purposes,
            "structures": e.structures,
            "categories": e.categories,
            "min_vram_gb": e.min_vram_gb,
            "est_runtime_seconds": runtime,
            "min_input_short_side_px": e.min_input_short_side_px,
            "benchmark_version": e.benchmark_version,
            "benchmark_scores": e.benchmark_scores,
            "known_limitations": e.known_limitations,
            "revision": e.revision,
            "updated_at": e.updated_at,
        }
    )


@router.get("", response_model=list[EngineOut])
def list_engines(_: PlatformAdmin, uow: UowDep) -> list[EngineOut]:
    return [to_out(e) for e in service.all_engines(uow.db)]


@router.get("/{model_id}", response_model=EngineOut)
def get_engine(model_id: ModelId, _: PlatformAdmin, uow: UowDep) -> EngineOut:
    return to_out(service.get(uow.db, model_id))


@router.patch("/{model_id}", response_model=EngineOut)
def update_engine(
    model_id: ModelId, body: EngineUpdate, admin: PlatformAdmin, uow: UowDep, request: Request
) -> EngineOut:
    settings: Settings = request.app.state.settings
    row = service.update(
        uow, admin.user_id, model_id, body, production=settings.app_env == "production"
    )
    uow.commit()
    return to_out(row)
