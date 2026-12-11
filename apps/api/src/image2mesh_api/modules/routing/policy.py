"""The engine router: a pure function from (request, engines, capacity) to a decision.

No database, no I/O, so every rule is covered by table-driven tests
(apps/api/tests/test_routing_policy.py). Decision order (PRD §2.2, PB Phase 4):

1. The user's purpose and structure come first. A planned profile, or a structure the
   purpose cannot use, answers UNSUPPORTED before anything else is looked at.
2. The inputs must be usable: at least one image, no blocking problem, confirmed by the user.
   Otherwise NEED_MORE_INPUT.
3. Every engine is checked against every rule, and *all* failed rules are kept so the answer
   can explain each exclusion: catalogue and adapter presence, enabled flag, mock in
   production, licence approval, verified capability, purpose, structure, output types, input
   mode, view count, view roles, subject category and minimum input resolution.
   A single-view engine is never used for a multi-view request (rule SINGLE_VIEW_ONLY), and a
   multi-view request is never cut down to one image behind the user's back.
4. Engines that pass need a live worker that serves them with enough GPU memory. If none has
   capacity the answer is UNAVAILABLE (try later), not a silent downgrade.
5. Ranking: measured benchmark score for the requested purpose (engines without a measured
   score come after those with one), then queue age, then measured runtime, then model id
   (unknown values last; the model id makes the order deterministic). An eligible engine the
   user asked for moves to the front.
6. The primary is the first; the fallback is the second, if any. Every engine in the ranked
   list satisfies the same purpose, structure and input requirements, so a fallback never
   weakens what was asked for.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import Enum
from typing import Literal

from image2mesh_api.modules.routing.profiles import PURPOSES, STRUCTURES, routable
from image2mesh_contracts import ANY_CATEGORY, Purpose, Structure


class Outcome(str, Enum):
    ROUTED = "ROUTED"
    NEED_MORE_INPUT = "NEED_MORE_INPUT"
    UNSUPPORTED = "UNSUPPORTED"
    UNAVAILABLE = "UNAVAILABLE"


@dataclass(frozen=True)
class Reason:
    code: str
    message: str


@dataclass(frozen=True)
class Candidate:
    """What the router knows about one registered engine."""

    model_id: str
    is_mock: bool = False
    implemented: bool = True
    in_catalog: bool = True
    enabled: bool = True
    input_modes: frozenset[str] = frozenset({"single_image"})
    max_views: int = 1
    accepted_view_roles: frozenset[str] = frozenset()
    output_types: frozenset[str] = frozenset({"mesh"})
    commercial_eligibility: str = "approved"
    capability_status: str = "verified"
    purposes: frozenset[str] = frozenset({Purpose.PRINT_3D.value})
    structures: frozenset[str] = frozenset({Structure.SINGLE_MESH.value})
    categories: frozenset[str] = frozenset({ANY_CATEGORY})
    min_vram_gb: float = 0
    est_runtime_max_s: int | None = None
    min_input_short_side_px: int | None = None
    benchmark_version: str | None = None
    benchmark_scores: Mapping[str, float] = field(default_factory=dict)


@dataclass(frozen=True)
class InputFacts:
    image_count: int
    confirmed: bool
    mode: Literal["single", "multi"]
    view_roles: tuple[str | None, ...] = ()
    min_short_side_px: int | None = None
    category: str = "UNKNOWN"
    blocking_codes: tuple[str, ...] = ()
    acknowledged_codes: tuple[str, ...] = ()


@dataclass(frozen=True)
class WorkerSlot:
    """One live inference worker able to serve a model. gpu_vram_gb None = CPU only."""

    gpu_vram_gb: float | None


@dataclass(frozen=True)
class Capacity:
    """Live workers per model id; None means worker status could not be read."""

    workers: Mapping[str, tuple[WorkerSlot, ...]] | None
    queue_age_s: Mapping[str, float] = field(default_factory=dict)


@dataclass(frozen=True)
class RouteRequest:
    purpose: Purpose
    structure: Structure
    inputs: InputFacts
    production: bool
    preferred_model_id: str | None = None


@dataclass(frozen=True)
class Exclusion:
    model_id: str
    reasons: tuple[Reason, ...]


@dataclass(frozen=True)
class Ranked:
    model_id: str
    benchmark_score: float | None
    benchmark_version: str | None
    queue_age_s: float | None
    est_runtime_max_s: int | None
    is_mock: bool


@dataclass(frozen=True)
class Decision:
    outcome: Outcome
    primary: str | None
    fallback: str | None
    reasons: tuple[Reason, ...]
    warnings: tuple[Reason, ...]
    ranked: tuple[Ranked, ...]
    excluded: tuple[Exclusion, ...]


# Engine rules that depend on the engine's state rather than on this request. Hidden from
# regular users (they reveal operator-only registry state); shown to platform admins.
OPERATOR_REASONS = frozenset(
    {
        "NOT_IN_CATALOG",
        "NOT_IMPLEMENTED",
        "DISABLED",
        "MOCK_IN_PRODUCTION",
        "LICENSE_NOT_APPROVED",
        "CAPABILITY_NOT_VERIFIED",
    }
)
# Exclusions the user can fix by supplying more or better input.
_MORE_INPUT = frozenset({"NEEDS_MORE_VIEWS", "INPUT_RESOLUTION_TOO_LOW", "VIEW_ROLES_NOT_ACCEPTED"})


def _operator_reasons(c: Candidate, req: RouteRequest) -> list[Reason]:
    checks = [
        (not c.in_catalog, "NOT_IN_CATALOG", "Retired: no longer in the engine catalogue."),
        (not c.implemented, "NOT_IMPLEMENTED", "No adapter for this engine exists yet."),
        (not c.enabled, "DISABLED", "Disabled by an administrator."),
        (
            c.is_mock and req.production,
            "MOCK_IN_PRODUCTION",
            "Development-only mock; never used in production.",
        ),
        (
            not c.is_mock and c.commercial_eligibility != "approved",
            "LICENSE_NOT_APPROVED",
            f"Commercial licence status is '{c.commercial_eligibility}', not approved.",
        ),
        (
            c.capability_status != "verified",
            "CAPABILITY_NOT_VERIFIED",
            f"Capability status is '{c.capability_status}', not verified.",
        ),
    ]
    return [Reason(code, message) for failed, code, message in checks if failed]


def _intent_reasons(c: Candidate, req: RouteRequest) -> list[Reason]:
    r: list[Reason] = []
    if req.purpose.value not in c.purposes:
        r.append(Reason("PURPOSE_NOT_SUPPORTED", f"Not registered for {req.purpose.value}."))
    if req.structure.value not in c.structures:
        r.append(Reason("STRUCTURE_NOT_SUPPORTED", f"Not registered for {req.structure.value}."))
    missing = PURPOSES[req.purpose].required_outputs - c.output_types
    if missing:
        r.append(Reason("OUTPUT_TYPE_MISSING", f"Does not produce: {', '.join(sorted(missing))}."))
    return r


def _view_reasons(c: Candidate, inp: InputFacts) -> list[Reason]:
    accepted = ", ".join(sorted(c.accepted_view_roles))
    if inp.mode == "single":
        if "single_image" in c.input_modes:
            return []
        return [
            Reason(
                "NEEDS_MORE_VIEWS",
                f"Multi-view engine: needs 2 or more labelled views ({accepted}).",
            )
        ]
    if "multi_view" not in c.input_modes:
        return [
            Reason("SINGLE_VIEW_ONLY", "Single-view engine. It is never used as a multi-view one.")
        ]
    if inp.image_count > c.max_views:
        return [Reason("TOO_MANY_VIEWS", f"Accepts at most {c.max_views} views.")]
    bad = sorted({role or "unlabelled" for role in inp.view_roles} - set(c.accepted_view_roles))
    if bad:
        return [
            Reason(
                "VIEW_ROLES_NOT_ACCEPTED",
                f"Does not accept the view(s): {', '.join(bad)}. Accepted: {accepted}.",
            )
        ]
    return []


def _subject_reasons(c: Candidate, inp: InputFacts) -> list[Reason]:
    r: list[Reason] = []
    if ANY_CATEGORY not in c.categories and inp.category not in c.categories:
        if inp.category == "UNKNOWN":
            r.append(
                Reason(
                    "CATEGORY_UNKNOWN",
                    "Restricted to specific subject classes, and the subject class of these "
                    "images is unknown.",
                )
            )
        else:
            r.append(
                Reason("CATEGORY_NOT_SUPPORTED", f"Not registered for {inp.category} subjects.")
            )
    floor, smallest = c.min_input_short_side_px, inp.min_short_side_px
    if floor is not None and smallest is not None and smallest < floor:
        r.append(
            Reason(
                "INPUT_RESOLUTION_TOO_LOW",
                f"Needs images at least {floor} px on the short side; the smallest is "
                f"{smallest} px.",
            )
        )
    return r


def _engine_reasons(c: Candidate, req: RouteRequest) -> list[Reason]:
    return (
        _operator_reasons(c, req)
        + _intent_reasons(c, req)
        + _view_reasons(c, req.inputs)
        + _subject_reasons(c, req.inputs)
    )


def _has_capacity(c: Candidate, capacity: Capacity) -> bool:
    if capacity.workers is None:
        return False
    return any(
        c.min_vram_gb == 0 or (slot.gpu_vram_gb or 0) >= c.min_vram_gb
        for slot in capacity.workers.get(c.model_id, ())
    )


def _score(c: Candidate, purpose: Purpose) -> float | None:
    if c.benchmark_version is None:
        return None
    return c.benchmark_scores.get(purpose.value)


def _rank_key(r: Ranked) -> tuple[bool, float, bool, float, bool, int, str]:
    return (
        r.benchmark_score is None,
        -(r.benchmark_score or 0.0),
        r.queue_age_s is None,
        r.queue_age_s or 0.0,
        r.est_runtime_max_s is None,
        r.est_runtime_max_s or 0,
        r.model_id,
    )


def _stop(outcome: Outcome, reasons: list[Reason], excluded: list[Exclusion]) -> Decision:
    return Decision(
        outcome,
        None,
        None,
        tuple(reasons),
        (),
        (),
        tuple(sorted(excluded, key=lambda e: e.model_id)),
    )


def _profile_reasons(req: RouteRequest) -> list[Reason]:
    purpose, structure = PURPOSES[req.purpose], STRUCTURES[req.structure]
    r: list[Reason] = []
    if not routable(purpose.availability):
        r.append(Reason("PURPOSE_NOT_AVAILABLE", f"{purpose.label}: {purpose.note}"))
    if not routable(structure.availability):
        r.append(Reason("STRUCTURE_NOT_AVAILABLE", f"{structure.label}: {structure.note}"))
    if req.structure not in purpose.structures:
        r.append(
            Reason(
                "STRUCTURE_INCOMPATIBLE", f"{structure.label} is not offered for {purpose.label}."
            )
        )
    return r


def _input_reasons(inp: InputFacts) -> list[Reason]:
    r: list[Reason] = []
    if inp.image_count == 0:
        r.append(Reason("NO_INPUT", "Upload at least one reference image."))
    if inp.blocking_codes:
        codes = ", ".join(sorted(set(inp.blocking_codes)))
        r.append(Reason("INPUT_BLOCKING", f"Fix the blocking input problems first: {codes}."))
    if inp.image_count and not inp.confirmed:
        r.append(Reason("INPUTS_NOT_CONFIRMED", "Review and confirm the input images first."))
    return r


def route(req: RouteRequest, engines: list[Candidate], capacity: Capacity) -> Decision:
    # 1. User intent, then 2. inputs.
    if reasons := _profile_reasons(req):
        return _stop(Outcome.UNSUPPORTED, reasons, [])
    if reasons := _input_reasons(req.inputs):
        return _stop(Outcome.NEED_MORE_INPUT, reasons, [])

    # 3. Engine filtering, keeping every reason.
    excluded: list[Exclusion] = []
    eligible: list[Candidate] = []
    for c in sorted(engines, key=lambda e: e.model_id):
        if engine_reasons := _engine_reasons(c, req):
            excluded.append(Exclusion(c.model_id, tuple(engine_reasons)))
        else:
            eligible.append(c)
    if not eligible:
        return _no_eligible(req, excluded)

    # 4. Capacity.
    if capacity.workers is None:
        unknown = Reason(
            "WORKER_STATUS_UNAVAILABLE", "Worker status could not be read. Try again shortly."
        )
        return _stop(Outcome.UNAVAILABLE, [unknown], excluded)
    ready = [c for c in eligible if _has_capacity(c, capacity)]
    for c in eligible:
        if c not in ready:
            need = f"{c.min_vram_gb:g} GB GPU" if c.min_vram_gb else "a worker"
            excluded.append(
                Exclusion(
                    c.model_id, (Reason("NO_CAPACITY", f"No live worker serves it with {need}."),)
                )
            )
    if not ready:
        busy = Reason(
            "NO_WORKER_CAPACITY",
            "Suitable engines exist, but no worker with enough GPU memory is online for them. "
            "Try again later.",
        )
        return _stop(Outcome.UNAVAILABLE, [busy], excluded)

    # 5. Ranking, then 6. explanation.
    ranked = sorted(
        (
            Ranked(
                c.model_id,
                _score(c, req.purpose),
                c.benchmark_version,
                capacity.queue_age_s.get(c.model_id),
                c.est_runtime_max_s,
                c.is_mock,
            )
            for c in ready
        ),
        key=_rank_key,
    )
    return _explain(req, ranked, excluded)


def _explain(req: RouteRequest, ranked: list[Ranked], excluded: list[Exclusion]) -> Decision:
    purpose, structure, inp = PURPOSES[req.purpose], STRUCTURES[req.structure], req.inputs
    reasons: list[Reason] = []
    warnings: list[Reason] = []
    if req.preferred_model_id is not None:
        chosen = [r for r in ranked if r.model_id == req.preferred_model_id]
        if chosen:
            ranked = chosen + [r for r in ranked if r.model_id != req.preferred_model_id]
            reasons.append(Reason("USER_SELECTED", "You chose this engine."))
        else:
            warnings.append(
                Reason(
                    "PREFERRED_ENGINE_NOT_ELIGIBLE",
                    "The engine you chose cannot take this request; see the excluded list.",
                )
            )
    primary, fallback = ranked[0], ranked[1] if len(ranked) > 1 else None
    mode_text = "one image" if inp.mode == "single" else f"{inp.image_count} labelled views"
    reasons.append(
        Reason(
            "MATCHES_REQUEST",
            f"Supports {purpose.label}, {structure.label} and {mode_text}, is enabled, "
            "verified and licence-approved, and a worker is online for it.",
        )
    )
    if primary.benchmark_score is not None:
        reasons.append(
            Reason(
                "BEST_BENCHMARK",
                f"Measured {req.purpose.value} score {primary.benchmark_score:.2f} "
                f"(benchmark {primary.benchmark_version}).",
            )
        )
    else:
        warnings.append(
            Reason(
                "NO_BENCHMARK",
                f"No measured {req.purpose.value} benchmark for this engine; "
                "ranking did not use quality scores.",
            )
        )
    warnings.extend(_warnings(req, primary, fallback))
    return Decision(
        Outcome.ROUTED,
        primary.model_id,
        fallback.model_id if fallback else None,
        tuple(reasons),
        tuple(warnings),
        tuple(ranked),
        tuple(sorted(excluded, key=lambda e: e.model_id)),
    )


def _warnings(req: RouteRequest, primary: Ranked, fallback: Ranked | None) -> list[Reason]:
    inp = req.inputs
    w: list[Reason] = []
    if fallback is None:
        w.append(Reason("NO_FALLBACK", "No second eligible engine is available."))
    if primary.is_mock or (fallback is not None and fallback.is_mock):
        w.append(
            Reason(
                "MOCK_ENGINE",
                "Development-only mock engine: the result is a placeholder, not a "
                "reconstruction of your images.",
            )
        )
    purpose = PURPOSES[req.purpose]
    if purpose.availability == "experimental":
        w.append(Reason("PROFILE_EXPERIMENTAL", purpose.note))
    if inp.category == "UNKNOWN":
        w.append(
            Reason(
                "CATEGORY_UNKNOWN",
                "Subject class is unknown (no classifier installed); only engines that accept "
                "any subject were considered.",
            )
        )
    if inp.acknowledged_codes:
        codes = ", ".join(sorted(set(inp.acknowledged_codes)))
        w.append(
            Reason(
                "INPUT_WARNINGS_ACKNOWLEDGED",
                f"You accepted input warnings that may lower quality: {codes}.",
            )
        )
    return w


def _no_eligible(req: RouteRequest, excluded: list[Exclusion]) -> Decision:
    def codes(e: Exclusion) -> set[str]:
        return {r.code for r in e.reasons}

    fixable = [e for e in excluded if codes(e) <= _MORE_INPUT]
    if fixable:
        seen: dict[str, Reason] = {}
        for e in fixable:
            for r in e.reasons:
                seen.setdefault(r.code, Reason(r.code, r.message))
        return _stop(Outcome.NEED_MORE_INPUT, list(seen.values()), excluded)
    if req.inputs.mode == "multi" and any(codes(e) == {"SINGLE_VIEW_ONLY"} for e in excluded):
        reason = Reason(
            "MULTI_VIEW_NOT_AVAILABLE",
            "No enabled engine accepts several views. Single-view engines are never used as "
            "multi-view. To use one, keep a single image and confirm in single mode.",
        )
    elif any(codes(e) == {"TOO_MANY_VIEWS"} for e in excluded):
        reason = Reason("TOO_MANY_VIEWS", "Remove views: no engine accepts this many.")
    elif req.inputs.category == "UNKNOWN" and any("CATEGORY_UNKNOWN" in codes(e) for e in excluded):
        reason = Reason(
            "NO_ELIGIBLE_ENGINE",
            "No eligible engine. Some engines need a known subject class, and this subject's "
            "class is unknown.",
        )
    else:
        reason = Reason("NO_ELIGIBLE_ENGINE", "No enabled engine supports this request yet.")
    return _stop(Outcome.UNSUPPORTED, [reason], excluded)
