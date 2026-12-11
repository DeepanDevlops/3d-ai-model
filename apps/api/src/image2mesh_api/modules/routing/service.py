"""Routing service: gathers the facts for one project and asks the pure router.

Phase 4 only *previews* a route: nothing is persisted, queued or reserved. Phase 4B records
the decision on the job it creates. Queue age is always unknown until that job queue exists.
"""

from __future__ import annotations

import uuid
from collections import defaultdict

from sqlalchemy.orm import Session

from image2mesh_api.modules.engine_registry import service as engines
from image2mesh_api.modules.identity.service import Authenticated
from image2mesh_api.modules.input_qa import service as inputs
from image2mesh_api.modules.routing.policy import (
    Candidate,
    Capacity,
    Decision,
    InputFacts,
    Outcome,
    RouteRequest,
    WorkerSlot,
    route,
)
from image2mesh_contracts import (
    ImageAnalysis,
    Purpose,
    Severity,
    Structure,
    SubjectCategory,
    WorkerHeartbeat,
)

__all__ = ["Decision", "Outcome"]  # re-exported for the jobs module


def candidates(db: Session) -> list[Candidate]:
    out: list[Candidate] = []
    for e in engines.all_engines(db):
        out.append(
            Candidate(
                model_id=e.model_id,
                is_mock=e.is_mock,
                implemented=e.implemented,
                in_catalog=e.in_catalog,
                enabled=e.enabled,
                input_modes=frozenset(e.input_modes),
                max_views=e.max_views,
                accepted_view_roles=frozenset(e.accepted_view_roles),
                output_types=frozenset(e.output_types),
                commercial_eligibility=e.commercial_eligibility,
                capability_status=e.capability_status,
                purposes=frozenset(e.purposes),
                structures=frozenset(e.structures),
                categories=frozenset(e.categories),
                min_vram_gb=e.min_vram_gb,
                est_runtime_max_s=e.est_runtime_max_s,
                min_input_short_side_px=e.min_input_short_side_px,
                benchmark_version=e.benchmark_version,
                benchmark_scores={str(k): float(v) for k, v in e.benchmark_scores.items()},
            )
        )
    return out


def capacity_from(heartbeats: list[WorkerHeartbeat] | None) -> Capacity:
    if heartbeats is None:
        return Capacity(workers=None)
    slots: dict[str, list[WorkerSlot]] = defaultdict(list)
    for hb in heartbeats:
        for model_id in hb.adapters:
            slots[model_id].append(WorkerSlot(hb.gpu_vram_gb))
    return Capacity(workers={k: tuple(v) for k, v in slots.items()})


def input_facts(db: Session, auth: Authenticated, project_id: uuid.UUID) -> InputFacts:
    s = inputs.summary(db, auth, project_id)
    analyses = [ImageAnalysis.model_validate(i.analysis) for i in s.images]
    categories = {a.subject.category for a in analyses}
    category = (
        next(iter(categories)).value if len(categories) == 1 else SubjectCategory.UNKNOWN.value
    )
    acknowledged = set(s.input_set.acknowledged) if s.input_set else set()
    confirmed = s.input_set is not None and s.input_set.status == "confirmed"
    return InputFacts(
        image_count=len(s.images),
        confirmed=confirmed,
        mode="multi" if s.mode == "multi" else "single",
        view_roles=tuple(i.view_role for i in s.images),
        min_short_side_px=min((min(i.width, i.height) for i in s.images), default=None),
        category=category,
        blocking_codes=tuple(
            k.issue.code for k in s.issues if k.issue.severity is Severity.BLOCKING
        ),
        acknowledged_codes=tuple(
            k.issue.code for k in s.issues if confirmed and k.key in acknowledged
        ),
    )


def preview(
    db: Session,
    auth: Authenticated,
    project_id: uuid.UUID,
    *,
    purpose: Purpose,
    structure: Structure,
    preferred_model_id: str | None,
    heartbeats: list[WorkerHeartbeat] | None,
    production: bool,
) -> Decision:
    facts = input_facts(db, auth, project_id)  # authorizes (404 for foreign projects)
    request = RouteRequest(purpose, structure, facts, production, preferred_model_id)
    return route(request, candidates(db), capacity_from(heartbeats))


def decision_json(d: Decision) -> dict[str, object]:
    """The decision as stored on a job: everything except engine-by-engine exclusions."""
    return {
        "outcome": d.outcome.value,
        "primary": d.primary,
        "fallback": d.fallback,
        "reasons": [{"code": r.code, "message": r.message} for r in d.reasons],
        "warnings": [{"code": r.code, "message": r.message} for r in d.warnings],
    }
