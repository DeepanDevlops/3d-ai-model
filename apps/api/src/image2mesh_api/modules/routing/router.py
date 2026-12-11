"""/api/v1/routing/profiles and /api/v1/projects/{project_id}/routing/preview."""

from __future__ import annotations

import logging
import uuid

from fastapi import APIRouter, Request

from image2mesh_api.config import Settings
from image2mesh_api.db import UowDep
from image2mesh_api.health import DependencyProbes
from image2mesh_api.modules.identity.deps import CurrentUser
from image2mesh_api.modules.identity.service import is_platform_admin
from image2mesh_api.modules.routing import service
from image2mesh_api.modules.routing.policy import OPERATOR_REASONS, Decision, Reason
from image2mesh_api.modules.routing.profiles import PURPOSES, STRUCTURES
from image2mesh_api.modules.routing.schemas import (
    ExclusionOut,
    ProfilesOut,
    PurposeOut,
    RankedOut,
    ReasonOut,
    RouteDecisionOut,
    RoutePreviewRequest,
    StructureOut,
)
from image2mesh_contracts import WorkerHeartbeat

logger = logging.getLogger(__name__)
router = APIRouter(tags=["routing"])


@router.get("/api/v1/routing/profiles", response_model=ProfilesOut)
def profiles(_: CurrentUser) -> ProfilesOut:
    return ProfilesOut(
        purposes=[
            PurposeOut(
                purpose=p.purpose,
                label=p.label,
                description=p.description,
                availability=p.availability,
                structures=list(p.structures),
                note=p.note,
            )
            for p in PURPOSES.values()
        ],
        structures=[
            StructureOut(
                structure=s.structure,
                label=s.label,
                description=s.description,
                availability=s.availability,
                note=s.note,
            )
            for s in STRUCTURES.values()
        ],
    )


def _reasons(items: tuple[Reason, ...]) -> list[ReasonOut]:
    return [ReasonOut(code=r.code, message=r.message) for r in items]


def _out(body: RoutePreviewRequest, d: Decision, *, admin: bool) -> RouteDecisionOut:
    visible = [
        e for e in d.excluded if admin or not ({r.code for r in e.reasons} & OPERATOR_REASONS)
    ]
    return RouteDecisionOut(
        outcome=d.outcome.value,
        purpose=body.purpose,
        structure=body.structure,
        primary=d.primary,
        fallback=d.fallback,
        reasons=_reasons(d.reasons),
        warnings=_reasons(d.warnings),
        ranked=[
            RankedOut(
                model_id=r.model_id,
                benchmark_score=r.benchmark_score,
                benchmark_version=r.benchmark_version,
                queue_age_seconds=r.queue_age_s,
                est_runtime_max_seconds=r.est_runtime_max_s,
                is_mock=r.is_mock,
            )
            for r in d.ranked
        ],
        excluded=[ExclusionOut(model_id=e.model_id, reasons=_reasons(e.reasons)) for e in visible],
        hidden_exclusions=len(d.excluded) - len(visible),
    )


def _heartbeats(probes: DependencyProbes) -> list[WorkerHeartbeat] | None:
    try:
        return probes.inference_workers()
    except Exception:  # Redis trouble: report "worker status unknown", never guess capacity
        logger.warning("worker heartbeat read failed", exc_info=True)
        return None


@router.post("/api/v1/projects/{project_id}/routing/preview", response_model=RouteDecisionOut)
def preview(
    project_id: uuid.UUID,
    body: RoutePreviewRequest,
    auth: CurrentUser,
    uow: UowDep,
    request: Request,
) -> RouteDecisionOut:
    settings: Settings = request.app.state.settings
    decision = service.preview(
        uow.db,
        auth,
        project_id,
        purpose=body.purpose,
        structure=body.structure,
        preferred_model_id=body.preferred_model_id,
        heartbeats=_heartbeats(request.app.state.probes),
        production=settings.app_env == "production",
    )
    return _out(body, decision, admin=is_platform_admin(uow.db, auth.user_id))
