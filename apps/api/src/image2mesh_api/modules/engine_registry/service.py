"""Engine registry service (ADR-0005, PB Phase 4).

- ``sync_catalog`` copies code-owned facts from the shared catalogue into the table. New
  engines start disabled. If a code-owned fact of an existing engine changes (new version,
  different input modes...), the engine is disabled, since what was approved is no longer
  what runs; a new version also clears the benchmark. Engines that left the catalogue, and
  mock engines in production, are retired (disabled, ``in_catalog=false``).
- ``update`` applies an admin edit after checking the result against the onboarding rules,
  and records one audit event listing every changed field (old and new value).
- ``all_engines`` gives the router a read-only list; the router does its own filtering so it
  can explain every exclusion.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any, TypeAlias

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from image2mesh_api.db import UnitOfWork
from image2mesh_api.errors import AppError, not_found
from image2mesh_api.modules.audit import service as audit
from image2mesh_api.modules.engine_registry.models import Engine
from image2mesh_api.modules.engine_registry.schemas import EngineUpdate
from image2mesh_contracts import ENGINE_CATALOG, EngineSpec

EngineRecord: TypeAlias = Engine

# Serialises concurrent catalogue syncs (arbitrary constant, unique within this database).
_SYNC_LOCK_KEY = 4_204_017_001

CODE_OWNED = (
    "version",
    "adapter",
    "implemented",
    "is_mock",
    "input_modes",
    "max_views",
    "accepted_view_roles",
    "output_types",
    "license_id",
)


def _code_facts(spec: EngineSpec) -> dict[str, Any]:
    meta = spec.metadata
    return {
        "version": meta.version,
        "adapter": spec.adapter,
        "implemented": spec.implemented,
        "is_mock": meta.is_mock,
        "input_modes": [m.value for m in meta.input_modes],
        "max_views": meta.max_views,
        "accepted_view_roles": list(spec.accepted_view_roles),
        "output_types": list(meta.output_types),
        "license_id": meta.license_id,
    }


def _new_row(spec: EngineSpec) -> Engine:
    meta, d = spec.metadata, spec.defaults
    return Engine(
        model_id=meta.model_id,
        **_code_facts(spec),
        in_catalog=True,
        enabled=False,
        commercial_eligibility=meta.commercial_eligibility.value,
        capability_status=meta.capability_status.value,
        purposes=[p.value for p in d.purposes],
        structures=[s.value for s in d.structures],
        categories=list(d.categories),
        min_vram_gb=meta.min_vram_gb,
        est_runtime_min_s=d.est_runtime_seconds[0] if d.est_runtime_seconds else None,
        est_runtime_max_s=d.est_runtime_seconds[1] if d.est_runtime_seconds else None,
        min_input_short_side_px=d.min_input_short_side_px,
        benchmark_version=None,
        benchmark_scores={},
        known_limitations=list(meta.known_limitations),
        revision=1,
    )


@dataclass(frozen=True)
class SyncResult:
    registered: list[str]
    changed: list[str]
    retired: list[str]


def sync_catalog(
    db: Session,
    *,
    production: bool,
    request_id: str,
    catalog: tuple[EngineSpec, ...] = ENGINE_CATALOG,
) -> SyncResult:
    """Idempotent. The caller commits."""
    db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _SYNC_LOCK_KEY})
    wanted = {s.model_id: s for s in catalog if not (production and s.metadata.is_mock)}
    rows = {e.model_id: e for e in db.execute(select(Engine).with_for_update()).scalars()}
    result = SyncResult([], [], [])

    for model_id, spec in sorted(wanted.items()):
        row = rows.get(model_id)
        if row is None:
            db.add(_new_row(spec))
            result.registered.append(model_id)
            _audit(
                db, "engine.registered", model_id, request_id, {"version": spec.metadata.version}
            )
            continue
        facts = _code_facts(spec)
        changes = {k: [getattr(row, k), v] for k, v in facts.items() if getattr(row, k) != v}
        if not changes and row.in_catalog:
            continue
        for key, (_, new) in changes.items():
            setattr(row, key, new)
        if not row.in_catalog:
            changes["in_catalog"] = [False, True]
            row.in_catalog = True
        if "version" in changes and (row.benchmark_version or row.benchmark_scores):
            changes["benchmark_version"] = [row.benchmark_version, None]
            row.benchmark_version, row.benchmark_scores = None, {}
        if row.enabled and set(changes) - {"in_catalog"}:
            changes["enabled"] = [True, False]
            row.enabled = False
        row.revision += 1
        result.changed.append(model_id)
        _audit(db, "engine.catalog_changed", model_id, request_id, {"changes": changes})

    for model_id, row in sorted(rows.items()):
        if model_id in wanted or (not row.in_catalog and not row.enabled):
            continue
        changes = {"in_catalog": [row.in_catalog, False]}
        if row.enabled:
            changes["enabled"] = [True, False]
        row.in_catalog, row.enabled = False, False
        row.revision += 1
        result.retired.append(model_id)
        _audit(db, "engine.retired", model_id, request_id, {"changes": changes})
    db.flush()
    return result


def _audit(
    db: Session,
    action: str,
    model_id: str,
    request_id: str | None,
    details: dict[str, Any],
    actor: uuid.UUID | None = None,
) -> None:
    audit.record(
        db,
        action,
        actor_user_id=actor,
        target_type="engine",
        request_id=request_id,
        details={"model_id": model_id, **details},
    )


# --------------------------------------------------------------------------- reads


def all_engines(db: Session) -> list[Engine]:
    return list(db.execute(select(Engine).order_by(Engine.model_id)).scalars())


def get(db: Session, model_id: str) -> Engine:
    row = db.get(Engine, model_id)
    if row is None:
        raise not_found()
    return row


# --------------------------------------------------------------------------- admin edits


def enable_blockers(row: Engine, *, production: bool) -> list[str]:
    """Why this engine (in its current state) may not be enabled. Empty means it may."""
    blockers: list[str] = []
    if not row.in_catalog:
        blockers.append("NOT_IN_CATALOG")
    if not row.implemented:
        blockers.append("NOT_IMPLEMENTED")
    if row.capability_status != "verified":
        blockers.append("CAPABILITY_NOT_VERIFIED")
    if row.is_mock:
        if production:
            blockers.append("MOCK_IN_PRODUCTION")
    else:
        if row.commercial_eligibility != "approved":
            blockers.append("LICENSE_NOT_APPROVED")
        if row.benchmark_version is None:
            blockers.append("BENCHMARK_MISSING")
    return blockers


def _fields(body: EngineUpdate) -> dict[str, Any]:
    """The requested changes as column values."""
    sent = body.model_dump(exclude_unset=True, exclude={"revision"})
    out: dict[str, Any] = {}
    for key in (
        "enabled",
        "commercial_eligibility",
        "capability_status",
        "min_vram_gb",
        "benchmark_version",
        "known_limitations",
    ):
        if key in sent and sent[key] is not None:
            out[key] = sent[key]
    for key in ("purposes", "structures"):
        if key in sent and sent[key] is not None:
            out[key] = [v.value for v in getattr(body, key)]
    if body.categories is not None:
        out["categories"] = list(body.categories)
    if body.benchmark_scores is not None:
        out["benchmark_scores"] = {p.value: s for p, s in body.benchmark_scores.items()}
    if body.est_runtime_seconds is not None:
        out["est_runtime_min_s"], out["est_runtime_max_s"] = body.est_runtime_seconds
    if body.clear_est_runtime:
        out["est_runtime_min_s"] = out["est_runtime_max_s"] = None
    if body.min_input_short_side_px is not None:
        out["min_input_short_side_px"] = body.min_input_short_side_px
    if body.clear_min_input_short_side:
        out["min_input_short_side_px"] = None
    return out


def update(
    uow: UnitOfWork,
    admin_user_id: uuid.UUID,
    model_id: str,
    body: EngineUpdate,
    *,
    production: bool,
) -> Engine:
    db = uow.db
    row = db.execute(
        select(Engine).where(Engine.model_id == model_id).with_for_update()
    ).scalar_one_or_none()
    if row is None:
        raise not_found()
    if body.revision != row.revision:
        raise AppError(
            409,
            "ENGINE_REVISION_CONFLICT",
            "This engine changed since you loaded it. Reload and apply your edit again.",
        )
    fields = _fields(body)
    eligibility = fields.get("commercial_eligibility", row.commercial_eligibility)
    if row.is_mock != (eligibility == "not_applicable"):
        raise AppError(
            422,
            "ELIGIBILITY_INVALID",
            "Mock engines are always 'not_applicable'; real engines never are.",
        )
    # Scores belong to one benchmark run: a new benchmark version replaces them.
    if "benchmark_version" in fields and fields["benchmark_version"] != row.benchmark_version:
        fields.setdefault("benchmark_scores", {})
    if fields.get("benchmark_scores") and not fields.get(
        "benchmark_version", row.benchmark_version
    ):
        raise AppError(
            422, "BENCHMARK_VERSION_REQUIRED", "Benchmark scores need the benchmark version."
        )

    changes = {k: [getattr(row, k), v] for k, v in fields.items() if getattr(row, k) != v}
    for key, (_, new) in changes.items():
        setattr(row, key, new)
    if row.enabled:
        blockers = enable_blockers(row, production=production)
        if blockers:
            raise AppError(
                409,
                "ENGINE_NOT_ENABLEABLE",
                "The engine cannot be enabled in this state: " + ", ".join(blockers) + ". "
                "Disable it, or fix these first (see the model onboarding checklist).",
            )
    if not changes:
        return row
    row.revision += 1
    row.updated_by = admin_user_id
    action = "engine.updated"
    if "enabled" in changes:
        action = "engine.enabled" if row.enabled else "engine.disabled"
    _audit(db, action, model_id, uow.request_id, {"changes": changes}, actor=admin_user_id)
    db.flush()
    db.refresh(row)
    return row
