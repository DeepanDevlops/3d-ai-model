"""Table-driven tests for the engine router (PB Phase 4 verification).

Covers every purpose and structure, view counts, poor quality, unknown category, no GPU,
licence-blocked and disabled engines, mocks in production, ranking, fallback and manual
choice. A randomised sweep checks the invariants over thousands of registry states:
the router never picks a disabled, unapproved, unverified, retired or unimplemented engine,
never a mock in production, and never a single-view engine for a multi-view request.
"""

from __future__ import annotations

import random
from dataclasses import replace

import pytest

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
from image2mesh_api.modules.routing.profiles import PURPOSES, STRUCTURES, routable
from image2mesh_contracts import Purpose, Structure

P, S = Purpose.PRINT_3D, Structure.SINGLE_MESH

SINGLE = InputFacts(image_count=1, confirmed=True, mode="single", view_roles=("front",))
MULTI3 = InputFacts(
    image_count=3, confirmed=True, mode="multi", view_roles=("front", "back", "left")
)

ENGINE = Candidate(model_id="single-a")
MV = Candidate(
    model_id="multi-a",
    input_modes=frozenset({"multi_view"}),
    max_views=4,
    accepted_view_roles=frozenset({"front", "back", "left", "right"}),
)
GPU16 = Candidate(model_id="gpu-a", min_vram_gb=16)


def cap(*model_ids: str, vram: float | None = None) -> Capacity:
    return Capacity(workers={m: (WorkerSlot(vram),) for m in model_ids})


def req(
    inputs: InputFacts = SINGLE,
    purpose: Purpose = P,
    structure: Structure = S,
    *,
    production: bool = False,
    preferred: str | None = None,
) -> RouteRequest:
    return RouteRequest(purpose, structure, inputs, production, preferred)


def codes(d: Decision) -> set[str]:
    return {r.code for r in d.reasons}


def excluded_codes(d: Decision, model_id: str) -> set[str]:
    return next({r.code for r in e.reasons} for e in d.excluded if e.model_id == model_id)


# ------------------------------------------------------------------ purposes x structures

PROFILE_CASES = [(p, s) for p in Purpose for s in Structure]


@pytest.mark.parametrize(("purpose", "structure"), PROFILE_CASES, ids=lambda v: v.value)
def test_every_purpose_and_structure(purpose: Purpose, structure: Structure) -> None:
    engine = replace(
        ENGINE,
        purposes=frozenset(p.value for p in Purpose),
        structures=frozenset(s.value for s in Structure),
        output_types=frozenset({"mesh", "glb"}),
    )
    d = route(req(purpose=purpose, structure=structure), [engine], cap("single-a"))
    allowed = (
        routable(PURPOSES[purpose].availability)
        and routable(STRUCTURES[structure].availability)
        and structure in PURPOSES[purpose].structures
    )
    if allowed:
        assert d.outcome is Outcome.ROUTED and d.primary == "single-a"
    else:
        assert d.outcome is Outcome.UNSUPPORTED and d.primary is None
        assert codes(d) & {
            "PURPOSE_NOT_AVAILABLE",
            "STRUCTURE_NOT_AVAILABLE",
            "STRUCTURE_INCOMPATIBLE",
        }


def test_only_print_single_mesh_is_routable_today() -> None:
    routable_pairs = [
        (p, s)
        for p, s in PROFILE_CASES
        if routable(PURPOSES[p].availability)
        and routable(STRUCTURES[s].availability)
        and s in PURPOSES[p].structures
    ]
    assert routable_pairs == [(P, S)]
    # Nothing claims to be verified before its phase gate.
    assert all(p.availability != "verified" for p in PURPOSES.values())
    assert all(s.availability != "verified" for s in STRUCTURES.values())


def test_articulated_is_incompatible_with_printing() -> None:
    d = route(req(structure=Structure.ARTICULATED_ASSEMBLY), [ENGINE], cap("single-a"))
    assert "STRUCTURE_INCOMPATIBLE" in codes(d)


# ------------------------------------------------------------------ table of single cases


CASES: list[tuple[str, RouteRequest, list[Candidate], Capacity, Outcome, str | None, str]] = [
    # (id, request, engines, capacity, outcome, primary, a reason/exclusion code)
    ("single view routed", req(), [ENGINE], cap("single-a"), Outcome.ROUTED, "single-a", ""),
    (
        "no images",
        req(InputFacts(image_count=0, confirmed=False, mode="single")),
        [ENGINE],
        cap("single-a"),
        Outcome.NEED_MORE_INPUT,
        None,
        "NO_INPUT",
    ),
    (
        "inputs not confirmed",
        req(replace(SINGLE, confirmed=False)),
        [ENGINE],
        cap("single-a"),
        Outcome.NEED_MORE_INPUT,
        None,
        "INPUTS_NOT_CONFIRMED",
    ),
    (
        "poor quality: blocking problem",
        req(replace(SINGLE, blocking_codes=("TOO_SMALL",))),
        [ENGINE],
        cap("single-a"),
        Outcome.NEED_MORE_INPUT,
        None,
        "INPUT_BLOCKING",
    ),
    (
        "poor quality: below the engine's resolution floor",
        req(replace(SINGLE, min_short_side_px=300)),
        [replace(ENGINE, min_input_short_side_px=512)],
        cap("single-a"),
        Outcome.NEED_MORE_INPUT,
        None,
        "INPUT_RESOLUTION_TOO_LOW",
    ),
    (
        "multi-view request, only single-view engines",
        req(MULTI3),
        [ENGINE],
        cap("single-a"),
        Outcome.UNSUPPORTED,
        None,
        "MULTI_VIEW_NOT_AVAILABLE",
    ),
    (
        "multi-view request, multi-view engine",
        req(MULTI3),
        [ENGINE, MV],
        cap("single-a", "multi-a"),
        Outcome.ROUTED,
        "multi-a",
        "",
    ),
    (
        "single image, only multi-view engines",
        req(),
        [MV],
        cap("multi-a"),
        Outcome.NEED_MORE_INPUT,
        None,
        "NEEDS_MORE_VIEWS",
    ),
    (
        "too many views",
        req(replace(MULTI3, image_count=4, view_roles=("front", "back", "left", "right"))),
        [replace(MV, max_views=3)],
        cap("multi-a"),
        Outcome.UNSUPPORTED,
        None,
        "TOO_MANY_VIEWS",
    ),
    (
        "view role the engine does not use",
        req(replace(MULTI3, view_roles=("front", "back", "top"))),
        [MV],
        cap("multi-a"),
        Outcome.NEED_MORE_INPUT,
        None,
        "VIEW_ROLES_NOT_ACCEPTED",
    ),
    (
        "unknown category, engine restricted to a class",
        req(),
        [replace(ENGINE, categories=frozenset({"PERSON"}))],
        cap("single-a"),
        Outcome.UNSUPPORTED,
        None,
        "NO_ELIGIBLE_ENGINE",
    ),
    (
        "unknown category, open engine",
        req(),
        [ENGINE],
        cap("single-a"),
        Outcome.ROUTED,
        "single-a",
        "",
    ),
    (
        "no GPU worker online",
        req(),
        [GPU16],
        Capacity(workers={}),
        Outcome.UNAVAILABLE,
        None,
        "NO_WORKER_CAPACITY",
    ),
    (
        "GPU too small",
        req(),
        [GPU16],
        cap("gpu-a", vram=12),
        Outcome.UNAVAILABLE,
        None,
        "NO_WORKER_CAPACITY",
    ),
    (
        "GPU large enough",
        req(),
        [GPU16],
        cap("gpu-a", vram=24),
        Outcome.ROUTED,
        "gpu-a",
        "",
    ),
    (
        "worker status unreadable",
        req(),
        [ENGINE],
        Capacity(workers=None),
        Outcome.UNAVAILABLE,
        None,
        "WORKER_STATUS_UNAVAILABLE",
    ),
    (
        "licence pending",
        req(),
        [replace(ENGINE, commercial_eligibility="pending_legal")],
        cap("single-a"),
        Outcome.UNSUPPORTED,
        None,
        "NO_ELIGIBLE_ENGINE",
    ),
    (
        "licence blocked",
        req(),
        [replace(ENGINE, commercial_eligibility="blocked")],
        cap("single-a"),
        Outcome.UNSUPPORTED,
        None,
        "NO_ELIGIBLE_ENGINE",
    ),
    (
        "disabled",
        req(),
        [replace(ENGINE, enabled=False)],
        cap("single-a"),
        Outcome.UNSUPPORTED,
        None,
        "NO_ELIGIBLE_ENGINE",
    ),
    (
        "experimental capability",
        req(),
        [replace(ENGINE, capability_status="experimental")],
        cap("single-a"),
        Outcome.UNSUPPORTED,
        None,
        "NO_ELIGIBLE_ENGINE",
    ),
    (
        "mock in development",
        req(),
        [replace(ENGINE, model_id="mock-x", is_mock=True, commercial_eligibility="not_applicable")],
        cap("mock-x"),
        Outcome.ROUTED,
        "mock-x",
        "",
    ),
    (
        "mock in production",
        req(production=True),
        [replace(ENGINE, model_id="mock-x", is_mock=True, commercial_eligibility="not_applicable")],
        cap("mock-x"),
        Outcome.UNSUPPORTED,
        None,
        "NO_ELIGIBLE_ENGINE",
    ),
    (
        "purpose not registered on the engine",
        req(),
        [replace(ENGINE, purposes=frozenset({Purpose.GAMING_REALTIME.value}))],
        cap("single-a"),
        Outcome.UNSUPPORTED,
        None,
        "NO_ELIGIBLE_ENGINE",
    ),
    (
        "engine lacks the required output type",
        req(),
        [replace(ENGINE, output_types=frozenset({"gaussians"}))],
        cap("single-a"),
        Outcome.UNSUPPORTED,
        None,
        "NO_ELIGIBLE_ENGINE",
    ),
    ("empty registry", req(), [], cap(), Outcome.UNSUPPORTED, None, "NO_ELIGIBLE_ENGINE"),
]


@pytest.mark.parametrize(
    ("request_", "engines", "capacity", "outcome", "primary", "code"),
    [c[1:] for c in CASES],
    ids=[c[0] for c in CASES],
)
def test_routing_table(
    request_: RouteRequest,
    engines: list[Candidate],
    capacity: Capacity,
    outcome: Outcome,
    primary: str | None,
    code: str,
) -> None:
    d = route(request_, engines, capacity)
    assert d.outcome is outcome, d
    assert d.primary == primary
    if code:
        assert code in codes(d), d.reasons
    if outcome is not Outcome.ROUTED:
        assert d.fallback is None and d.ranked == ()
    assert d.reasons, "every decision explains itself"


@pytest.mark.parametrize(
    ("engine", "expected"),
    [
        (replace(ENGINE, enabled=False), "DISABLED"),
        (replace(ENGINE, commercial_eligibility="pending_legal"), "LICENSE_NOT_APPROVED"),
        (replace(ENGINE, commercial_eligibility="blocked"), "LICENSE_NOT_APPROVED"),
        (replace(ENGINE, capability_status="unsupported"), "CAPABILITY_NOT_VERIFIED"),
        (replace(ENGINE, implemented=False), "NOT_IMPLEMENTED"),
        (replace(ENGINE, in_catalog=False), "NOT_IN_CATALOG"),
        (replace(ENGINE, categories=frozenset({"PERSON"})), "CATEGORY_UNKNOWN"),
    ],
)
def test_each_exclusion_is_explained(engine: Candidate, expected: str) -> None:
    d = route(req(), [engine], cap(engine.model_id))
    assert expected in excluded_codes(d, engine.model_id)


def test_all_failed_rules_are_reported_not_just_the_first() -> None:
    bad = replace(
        ENGINE, enabled=False, commercial_eligibility="blocked", capability_status="experimental"
    )
    d = route(req(), [bad], cap("single-a"))
    assert {"DISABLED", "LICENSE_NOT_APPROVED", "CAPABILITY_NOT_VERIFIED"} <= excluded_codes(
        d, "single-a"
    )


# ------------------------------------------------------------------ ranking and fallback


def test_measured_benchmark_ranks_first_and_explains() -> None:
    a = replace(ENGINE, model_id="a", benchmark_version="ben-1", benchmark_scores={P.value: 0.6})
    b = replace(ENGINE, model_id="b", benchmark_version="ben-1", benchmark_scores={P.value: 0.8})
    c = replace(ENGINE, model_id="c")  # unmeasured: after measured ones
    d = route(req(), [a, b, c], cap("a", "b", "c"))
    assert [r.model_id for r in d.ranked] == ["b", "a", "c"]
    assert (d.primary, d.fallback) == ("b", "a")
    assert "BEST_BENCHMARK" in codes(d)


def test_scores_without_benchmark_version_are_ignored() -> None:
    a = replace(ENGINE, model_id="a", benchmark_scores={P.value: 0.99})
    b = replace(ENGINE, model_id="b", benchmark_version="ben-1", benchmark_scores={P.value: 0.1})
    assert route(req(), [a, b], cap("a", "b")).primary == "b"


def test_queue_age_then_runtime_break_ties() -> None:
    a = replace(ENGINE, model_id="a", est_runtime_max_s=60)
    b = replace(ENGINE, model_id="b", est_runtime_max_s=30)
    capacity = Capacity(workers=cap("a", "b").workers, queue_age_s={"a": 5.0, "b": 50.0})
    assert route(req(), [a, b], capacity).primary == "a"
    assert route(req(), [a, b], cap("a", "b")).primary == "b"  # no queue data: runtime


def test_order_is_deterministic() -> None:
    engines = [replace(ENGINE, model_id=m) for m in ("z", "m", "a")]
    d = route(req(), engines, cap("z", "m", "a"))
    assert [r.model_id for r in d.ranked] == ["a", "m", "z"]


def test_no_benchmark_and_no_fallback_are_warned() -> None:
    d = route(req(), [ENGINE], cap("single-a"))
    warnings = {w.code for w in d.warnings}
    assert {"NO_BENCHMARK", "NO_FALLBACK", "CATEGORY_UNKNOWN", "PROFILE_EXPERIMENTAL"} <= warnings


def test_mock_route_is_flagged() -> None:
    mock = replace(ENGINE, model_id="mock-x", is_mock=True, commercial_eligibility="not_applicable")
    d = route(req(), [mock], cap("mock-x"))
    assert "MOCK_ENGINE" in {w.code for w in d.warnings}


def test_acknowledged_quality_warnings_are_carried_into_the_explanation() -> None:
    d = route(req(replace(SINGLE, acknowledged_codes=("BLURRY",))), [ENGINE], cap("single-a"))
    assert any(
        w.code == "INPUT_WARNINGS_ACKNOWLEDGED" and "BLURRY" in w.message for w in d.warnings
    )


def test_fallback_never_weakens_the_request() -> None:
    """A multi-view request never falls back to a single-view engine."""
    mv2 = replace(MV, model_id="multi-b")
    d = route(req(MULTI3), [MV, mv2, ENGINE], cap("multi-a", "multi-b", "single-a"))
    assert (d.primary, d.fallback) == ("multi-a", "multi-b")
    d = route(req(MULTI3), [MV, ENGINE], cap("multi-a", "single-a"))
    assert (d.primary, d.fallback) == ("multi-a", None)
    assert "SINGLE_VIEW_ONLY" in excluded_codes(d, "single-a")


def test_engine_without_capacity_is_not_a_fallback() -> None:
    d = route(req(), [ENGINE, GPU16], cap("single-a", "gpu-a", vram=None))
    assert (d.primary, d.fallback) == ("single-a", None)
    assert excluded_codes(d, "gpu-a") == {"NO_CAPACITY"}


def test_user_choice_wins_when_eligible() -> None:
    a, b = replace(ENGINE, model_id="a"), replace(ENGINE, model_id="b")
    d = route(req(preferred="b"), [a, b], cap("a", "b"))
    assert (d.primary, d.fallback) == ("b", "a") and "USER_SELECTED" in codes(d)


def test_user_choice_cannot_bypass_rules() -> None:
    a, b = replace(ENGINE, model_id="a"), replace(ENGINE, model_id="b", enabled=False)
    d = route(req(preferred="b"), [a, b], cap("a", "b"))
    assert d.primary == "a"
    assert "PREFERRED_ENGINE_NOT_ELIGIBLE" in {w.code for w in d.warnings}


# ------------------------------------------------------------------ invariants (randomised)


def _random_engine(rng: random.Random, i: int) -> Candidate:
    mock = rng.random() < 0.2
    multi = rng.random() < 0.4
    return Candidate(
        model_id=f"{'mock-' if mock else 'e'}{i}",
        is_mock=mock,
        implemented=rng.random() < 0.9,
        in_catalog=rng.random() < 0.9,
        enabled=rng.random() < 0.6,
        input_modes=frozenset({"multi_view"} if multi else {"single_image"})
        | (frozenset({"single_image"}) if multi and rng.random() < 0.5 else frozenset()),
        max_views=rng.choice([2, 3, 4]) if multi else 1,
        accepted_view_roles=frozenset(rng.sample(["front", "back", "left", "right"], 3))
        if multi
        else frozenset(),
        commercial_eligibility="not_applicable"
        if mock
        else rng.choice(["approved", "approved", "pending_legal", "blocked"]),
        capability_status=rng.choice(["verified", "verified", "experimental", "unsupported"]),
        categories=frozenset({"any"}) if rng.random() < 0.8 else frozenset({"PERSON"}),
        min_vram_gb=rng.choice([0, 8, 16, 24]),
        min_input_short_side_px=rng.choice([None, 512, 1024]),
        benchmark_version=rng.choice([None, "ben-1"]),
        benchmark_scores={P.value: rng.random()},
    )


def test_router_never_picks_an_ineligible_engine() -> None:
    rng = random.Random(20261211)  # noqa: S311 - reproducible test data, not security
    routed = 0
    for _ in range(3000):
        engines = [_random_engine(rng, i) for i in range(rng.randint(0, 6))]
        count = rng.choice([1, 1, 2, 3, 4])
        roles = tuple(rng.sample(["front", "back", "left", "right"], count))
        inputs = InputFacts(
            image_count=count,
            confirmed=True,
            mode="single" if count == 1 else "multi",
            view_roles=roles,
            min_short_side_px=rng.choice([300, 800, 2000]),
        )
        production = rng.random() < 0.5
        capacity = Capacity(
            workers={
                e.model_id: (WorkerSlot(rng.choice([None, 12.0, 24.0])),)
                for e in engines
                if rng.random() < 0.8
            }
        )
        d = route(req(inputs, production=production), engines, capacity)
        by_id = {e.model_id: e for e in engines}
        chosen = [m for m in (d.primary, d.fallback) if m is not None]
        if d.outcome is Outcome.ROUTED:
            routed += 1
            assert chosen
        else:
            assert not chosen
        for model_id in chosen:
            e = by_id[model_id]
            assert e.enabled and e.implemented and e.in_catalog
            assert e.capability_status == "verified"
            assert e.is_mock or e.commercial_eligibility == "approved"
            assert not (e.is_mock and production)
            if inputs.mode == "multi":
                assert "multi_view" in e.input_modes and count <= e.max_views
            else:
                assert "single_image" in e.input_modes
            slots = capacity.workers[model_id] if capacity.workers else ()
            assert any(e.min_vram_gb == 0 or (s.gpu_vram_gb or 0) >= e.min_vram_gb for s in slots)
    assert routed > 50  # the sweep exercised real routes, not only refusals
