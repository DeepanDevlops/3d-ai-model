"""Phase 4: engine registry, catalogue sync, admin API with audit, and routing preview."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any

import psycopg
import pytest
from fastapi import FastAPI
from sqlalchemy.orm import Session

from image2mesh_api import admin_cli
from image2mesh_api.config import get_settings
from image2mesh_api.db import UnitOfWork, make_engine
from image2mesh_api.errors import AppError
from image2mesh_api.modules.engine_registry import service as engines
from image2mesh_api.modules.engine_registry.schemas import EngineUpdate
from image2mesh_contracts import ENGINE_CATALOG, WorkerHeartbeat, WorkerKind
from image2mesh_contracts.engines import MOCK_CUBE

from .apiclient import (
    MemoryMailer,
    User,
    add_member,
    error_code,
    make_user,
    new_client,
    new_project,
    set_platform_admin,
    sync_engines,
    upload_image,
    without_request_id,
)
from .conftest import FakeProbes

pytestmark = pytest.mark.integration

ROUTE = {"purpose": "3D_PRINT", "structure": "SINGLE_MESH"}


def _audit(db_url: str, action_prefix: str) -> list[tuple[str, Any, dict[str, Any]]]:
    with psycopg.connect(db_url) as conn:
        rows = conn.execute(
            "SELECT action, actor_user_id, details FROM audit_events "
            "WHERE action LIKE %s ORDER BY created_at, id",
            (action_prefix + "%",),
        ).fetchall()
    return [(r[0], r[1], r[2]) for r in rows]


def _engine_row(db_url: str, model_id: str) -> dict[str, Any]:
    with psycopg.connect(db_url) as conn:
        cur = conn.execute("SELECT * FROM engines WHERE model_id = %s", (model_id,))
        names = [d.name for d in cur.description or []]
        row = cur.fetchone()
    assert row is not None
    return dict(zip(names, row, strict=True))


@pytest.fixture
def admin(app: FastAPI, mailer: MemoryMailer, clean_state: str) -> User:
    user = make_user(app, mailer, "ops@example.test")
    set_platform_admin(clean_state, user.email)
    return user


@pytest.fixture
def synced(clean_state: str) -> str:
    sync_engines(clean_state)
    return clean_state


def _heartbeat(*adapters: str, vram: float | None = None) -> WorkerHeartbeat:
    now = datetime.now(timezone.utc)
    return WorkerHeartbeat(
        worker_id="w1",
        kind=WorkerKind.INFERENCE,
        version="t",
        started_at=now,
        sent_at=now,
        adapters=adapters,
        gpu_vram_gb=vram,
    )


def _probes(app: FastAPI) -> FakeProbes:
    probes = app.state.probes
    assert isinstance(probes, FakeProbes)
    return probes


def _enable_mock(admin: User) -> None:
    rev = admin.get("/api/v1/admin/engines/mock-cube").json()["revision"]
    r = admin.patch("/api/v1/admin/engines/mock-cube", json={"revision": rev, "enabled": True})
    assert r.status_code == 200, r.text


# --------------------------------------------------------------------------- catalogue sync


def test_sync_registers_catalogue_disabled_and_is_idempotent(synced: str) -> None:
    for spec in ENGINE_CATALOG:
        row = _engine_row(synced, spec.model_id)
        assert row["enabled"] is False and row["in_catalog"] is True
        assert row["input_modes"] == [m.value for m in spec.metadata.input_modes]
        assert row["max_views"] == spec.metadata.max_views
    trellis = _engine_row(synced, "trellis-image-large")
    assert trellis["commercial_eligibility"] == "pending_legal"
    assert trellis["capability_status"] == "experimental"
    assert trellis["implemented"] is True and trellis["min_vram_gb"] == 16
    assert trellis["est_runtime_min_s"] is None  # never invented
    assert trellis["benchmark_version"] is None and trellis["benchmark_scores"] == {}
    registered = [a for a, _, _ in _audit(synced, "engine.")]
    assert registered == ["engine.registered"] * len(ENGINE_CATALOG)

    sync_engines(synced)
    assert len(_audit(synced, "engine.")) == len(ENGINE_CATALOG)  # nothing changed


def test_production_sync_retires_mock_engines(synced: str) -> None:
    with psycopg.connect(synced) as conn:
        conn.execute("UPDATE engines SET enabled = true WHERE model_id = 'mock-cube'")
    sync_engines(synced, production=True)
    row = _engine_row(synced, "mock-cube")
    assert row["enabled"] is False and row["in_catalog"] is False
    assert _audit(synced, "engine.retired")[0][2]["model_id"] == "mock-cube"


def test_code_owned_change_disables_engine_and_clears_benchmark(synced: str) -> None:
    with psycopg.connect(synced) as conn:
        conn.execute("UPDATE engines SET enabled = true WHERE model_id = 'mock-cube'")
    changed = MOCK_CUBE.model_copy(
        update={"metadata": MOCK_CUBE.metadata.model_copy(update={"version": "2"})}
    )
    engine = make_engine(synced)
    with Session(engine) as db:
        result = engines.sync_catalog(db, production=False, request_id="t", catalog=(changed,))
        db.commit()
    engine.dispose()
    assert result.changed == ["mock-cube"] and result.retired == ["trellis-image-large"]
    row = _engine_row(synced, "mock-cube")
    assert row["version"] == "2" and row["enabled"] is False
    details = _audit(synced, "engine.catalog_changed")[0][2]
    assert details["changes"]["version"] == ["1", "2"]
    assert details["changes"]["enabled"] == [True, False]


@pytest.mark.parametrize(
    "sql",
    [
        # unapproved, unverified, unimplemented engine
        "UPDATE engines SET enabled = true WHERE model_id = 'trellis-image-large'",
        # approved but no benchmark recorded
        "UPDATE engines SET enabled = true, implemented = true, capability_status = 'verified', "
        "commercial_eligibility = 'approved' WHERE model_id = 'trellis-image-large'",
        # a mock may never claim commercial approval
        "UPDATE engines SET commercial_eligibility = 'approved' WHERE model_id = 'mock-cube'",
        # only mock- ids may be mocks
        "UPDATE engines SET is_mock = true WHERE model_id = 'trellis-image-large'",
    ],
)
def test_database_refuses_unsafe_engine_states(synced: str, sql: str) -> None:
    with psycopg.connect(synced) as conn, pytest.raises(psycopg.errors.CheckViolation):
        conn.execute(sql)


# --------------------------------------------------------------------------- admin access


ADMIN_ROUTES = [
    ("GET", "/api/v1/admin/engines", None),
    ("GET", "/api/v1/admin/engines/{model_id}", None),
    ("PATCH", "/api/v1/admin/engines/{model_id}", {"revision": 1, "enabled": True}),
]


@pytest.mark.parametrize(("method", "path", "body"), ADMIN_ROUTES)
def test_admin_routes_refuse_non_admins_without_revealing_engines(
    app: FastAPI, mailer: MemoryMailer, synced: str, method: str, path: str, body: Any
) -> None:
    user = make_user(app, mailer)
    real = user.client.request(method, path.format(model_id="mock-cube"), json=body)
    fake = user.client.request(method, path.format(model_id="no-such-engine"), json=body)
    assert real.status_code == 403 and error_code(real) == "ADMIN_REQUIRED"
    assert without_request_id(real) == without_request_id(fake)
    anon = new_client(app).request(method, path.format(model_id="mock-cube"), json=body)
    assert anon.status_code == 401
    assert _engine_row(synced, "mock-cube")["enabled"] is False


def test_revoked_admin_loses_access_immediately(admin: User, synced: str) -> None:
    assert admin.get("/api/v1/admin/engines").status_code == 200
    set_platform_admin(synced, admin.email, False)
    assert admin.get("/api/v1/admin/engines").status_code == 403


def test_admin_cli_grants_and_revokes_with_audit(
    app: FastAPI, mailer: MemoryMailer, clean_state: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = make_user(app, mailer, "cli@example.test")
    monkeypatch.setenv("DATABASE_URL", clean_state)
    monkeypatch.setenv("REDIS_URL", os.environ["REDIS_URL"])
    get_settings.cache_clear()
    try:
        assert admin_cli.main(["grant", "CLI@example.test"]) == 0
        assert user.get("/api/v1/admin/engines").status_code == 200
        assert admin_cli.main(["grant", "nobody@example.test"]) == 1
        assert admin_cli.main(["revoke", "cli@example.test"]) == 0
        assert user.get("/api/v1/admin/engines").status_code == 403
    finally:
        get_settings.cache_clear()
    actions = [a for a, _, _ in _audit(clean_state, "platform_admin.")]
    assert actions == ["platform_admin.granted", "platform_admin.revoked"]


# --------------------------------------------------------------------------- admin edits


def test_admin_lists_and_reads_engines(admin: User, synced: str) -> None:
    listed = admin.get("/api/v1/admin/engines").json()
    assert [e["model_id"] for e in listed] == ["mock-cube", "trellis-image-large"]
    one = admin.get("/api/v1/admin/engines/trellis-image-large").json()
    assert one["input_modes"] == ["single_image"] and one["max_views"] == 1
    assert one["benchmark_scores"] == {} and one["est_runtime_seconds"] is None
    assert admin.get("/api/v1/admin/engines/no-such-engine").status_code == 404


def test_enabling_an_unready_engine_lists_what_is_missing(admin: User, synced: str) -> None:
    r = admin.patch(
        "/api/v1/admin/engines/trellis-image-large", json={"revision": 1, "enabled": True}
    )
    assert r.status_code == 409 and error_code(r) == "ENGINE_NOT_ENABLEABLE"
    message = r.json()["error"]["message"]
    assert "NOT_IMPLEMENTED" not in message  # Phase 5: the adapter exists
    for blocker in (
        "CAPABILITY_NOT_VERIFIED",
        "LICENSE_NOT_APPROVED",
        "BENCHMARK_MISSING",
    ):
        assert blocker in message
    assert _engine_row(synced, "trellis-image-large")["enabled"] is False
    assert _audit(synced, "engine.enabled") == []


def test_enable_disable_and_edit_are_audited_with_old_and_new_values(
    admin: User, synced: str
) -> None:
    r = admin.patch("/api/v1/admin/engines/mock-cube", json={"revision": 1, "enabled": True})
    assert r.status_code == 200, r.text
    assert r.json()["enabled"] is True and r.json()["revision"] == 2
    r = admin.patch(
        "/api/v1/admin/engines/mock-cube",
        json={"revision": 2, "min_input_short_side_px": 512, "est_runtime_seconds": [1, 2]},
    )
    assert r.status_code == 200 and r.json()["est_runtime_seconds"] == [1, 2]
    r = admin.patch("/api/v1/admin/engines/mock-cube", json={"revision": 3, "enabled": False})
    assert r.status_code == 200
    events = _audit(synced, "engine.")[len(ENGINE_CATALOG) :]
    assert [a for a, _, _ in events] == ["engine.enabled", "engine.updated", "engine.disabled"]
    assert all(actor == admin.id for _, actor, _ in events)
    assert events[0][2] == {"model_id": "mock-cube", "changes": {"enabled": [False, True]}}
    assert events[1][2]["changes"]["min_input_short_side_px"] == [None, 512]


def test_stale_revision_is_refused(admin: User, synced: str) -> None:
    assert (
        admin.patch(
            "/api/v1/admin/engines/mock-cube", json={"revision": 1, "known_limitations": ["a"]}
        ).status_code
        == 200
    )
    r = admin.patch("/api/v1/admin/engines/mock-cube", json={"revision": 1, "enabled": True})
    assert r.status_code == 409 and error_code(r) == "ENGINE_REVISION_CONFLICT"


@pytest.mark.parametrize(
    ("model_id", "body", "status", "code"),
    [
        # code-owned facts cannot be edited through the API
        ("mock-cube", {"input_modes": ["multi_view"]}, 422, "VALIDATION_ERROR"),
        ("mock-cube", {"max_views": 4}, 422, "VALIDATION_ERROR"),
        ("mock-cube", {"is_mock": False}, 422, "VALIDATION_ERROR"),
        ("mock-cube", {"commercial_eligibility": "approved"}, 422, "ELIGIBILITY_INVALID"),
        (
            "trellis-image-large",
            {"commercial_eligibility": "not_applicable"},
            422,
            "ELIGIBILITY_INVALID",
        ),
        ("mock-cube", {"categories": ["UNKNOWN"]}, 422, "VALIDATION_ERROR"),
        ("mock-cube", {"purposes": ["PRINTING"]}, 422, "VALIDATION_ERROR"),
        ("mock-cube", {"benchmark_scores": {"3D_PRINT": 1.5}}, 422, "VALIDATION_ERROR"),
        (
            "mock-cube",
            {"benchmark_scores": {"3D_PRINT": 0.5}},
            422,
            "BENCHMARK_VERSION_REQUIRED",
        ),
        ("mock-cube", {"est_runtime_seconds": [10, 5]}, 422, "VALIDATION_ERROR"),
    ],
)
def test_invalid_edits_are_refused(
    admin: User, synced: str, model_id: str, body: dict[str, Any], status: int, code: str
) -> None:
    r = admin.patch(f"/api/v1/admin/engines/{model_id}", json={"revision": 1, **body})
    assert r.status_code == status, r.text
    assert error_code(r) == code
    assert _engine_row(synced, model_id)["revision"] == 1


def test_new_benchmark_version_replaces_old_scores(admin: User, synced: str) -> None:
    r = admin.patch(
        "/api/v1/admin/engines/mock-cube",
        json={"revision": 1, "benchmark_version": "ben-1", "benchmark_scores": {"3D_PRINT": 0.4}},
    )
    assert r.json()["benchmark_scores"] == {"3D_PRINT": 0.4}
    r = admin.patch(
        "/api/v1/admin/engines/mock-cube", json={"revision": 2, "benchmark_version": "ben-2"}
    )
    assert r.json()["benchmark_scores"] == {}


def test_production_refuses_to_enable_a_mock(admin: User, synced: str) -> None:
    """E.g. a database promoted from development still holding the mock row."""
    engine = make_engine(synced)
    try:
        with Session(engine) as db:
            uow = UnitOfWork(db, MemoryMailer(), "t")
            body = EngineUpdate(revision=1, enabled=True)
            with pytest.raises(AppError) as err:
                engines.update(uow, admin.id, "mock-cube", body, production=True)
            assert err.value.code == "ENGINE_NOT_ENABLEABLE"
            assert "MOCK_IN_PRODUCTION" in err.value.message
            db.rollback()
            # The same edit outside production is allowed.
            assert engines.update(uow, admin.id, "mock-cube", body, production=False).enabled
            db.rollback()
    finally:
        engine.dispose()


# --------------------------------------------------------------------------- routing preview


@pytest.fixture
def owner(app: FastAPI, mailer: MemoryMailer) -> User:
    return make_user(app, mailer, "owner@example.test")


def _confirmed_project(owner: User, *images: tuple[str, str]) -> str:
    pid = new_project(owner)
    for fixture, role in images:
        assert upload_image(owner, pid, fixture, role).status_code == 201
    mode = "single" if len(images) == 1 else "multi"
    summary = owner.get(f"/api/v1/projects/{pid}/inputs").json()
    acks = [i["key"] for i in summary["issues"] if i["severity"] == "advisory"]
    r = owner.post(
        f"/api/v1/projects/{pid}/inputs/confirm", json={"mode": mode, "acknowledged_warnings": acks}
    )
    assert r.status_code == 204, r.text
    return pid


def _preview(user: User, pid: str, **body: Any) -> dict[str, Any]:
    r = user.post(f"/api/v1/projects/{pid}/routing/preview", json={**ROUTE, **body})
    assert r.status_code == 200, r.text
    out: dict[str, Any] = r.json()
    return out


def _codes(items: list[dict[str, Any]]) -> set[str]:
    return {i["code"] for i in items}


def test_profiles_are_listed_with_honest_availability(owner: User) -> None:
    body = owner.get("/api/v1/routing/profiles").json()
    purposes = {p["purpose"]: p["availability"] for p in body["purposes"]}
    assert purposes == {
        "3D_PRINT": "experimental",
        "GAMING_REALTIME": "planned",
        "WEBSITE_GLTF": "planned",
        "ANIMATION_RIGGING": "planned",
        "AR_VR": "planned",
        "GENERAL_EDITABLE": "planned",
    }
    structures = {s["structure"]: s["availability"] for s in body["structures"]}
    assert structures["SINGLE_MESH"] == "experimental"
    assert {v for k, v in structures.items() if k != "SINGLE_MESH"} == {"planned"}


def test_preview_end_to_end(app: FastAPI, owner: User, admin: User, synced: str) -> None:
    pid = _confirmed_project(owner, ("good_front.jpg", "front"))

    # Nothing enabled yet: unsupported, and operator-only exclusions are hidden from users.
    d = _preview(owner, pid)
    assert d["outcome"] == "UNSUPPORTED" and d["primary"] is None and d["preview"] is True
    assert d["excluded"] == [] and d["hidden_exclusions"] == 2

    # Enabled mock, but no worker online: unavailable, not a silent pick.
    _enable_mock(admin)
    d = _preview(owner, pid)
    assert d["outcome"] == "UNAVAILABLE" and _codes(d["reasons"]) == {"NO_WORKER_CAPACITY"}

    # A worker serving the mock comes online.
    _probes(app).workers = [_heartbeat("mock-cube")]
    d = _preview(owner, pid)
    assert (d["outcome"], d["primary"], d["fallback"]) == ("ROUTED", "mock-cube", None)
    assert {"MOCK_ENGINE", "NO_BENCHMARK", "NO_FALLBACK", "CATEGORY_UNKNOWN"} <= _codes(
        d["warnings"]
    )
    assert d["ranked"][0]["benchmark_score"] is None
    assert d["ranked"][0]["queue_age_seconds"] is None
    assert d["hidden_exclusions"] == 1  # trellis: disabled and not yet approved


def test_admin_sees_every_exclusion_reason(app: FastAPI, admin: User, synced: str) -> None:
    pid = _confirmed_project(admin, ("good_front.jpg", "front"))
    d = _preview(admin, pid)
    assert d["hidden_exclusions"] == 0
    trellis = next(e for e in d["excluded"] if e["model_id"] == "trellis-image-large")
    assert "NOT_IMPLEMENTED" not in _codes(trellis["reasons"])
    assert {
        "DISABLED",
        "LICENSE_NOT_APPROVED",
        "CAPABILITY_NOT_VERIFIED",
    } <= _codes(trellis["reasons"])


def test_trellis_needs_a_16gb_gpu_worker(app: FastAPI, admin: User, synced: str) -> None:
    """Even if it were approved, a 12 GB worker is not capacity for a 16 GB model."""
    with psycopg.connect(synced) as conn:
        conn.execute(
            "UPDATE engines SET implemented = true, capability_status = 'verified', "
            "commercial_eligibility = 'approved', benchmark_version = 'ben-test', enabled = true "
            "WHERE model_id = 'trellis-image-large'"
        )
    pid = _confirmed_project(admin, ("good_front.jpg", "front"))
    _probes(app).workers = [_heartbeat("trellis-image-large", vram=12)]
    d = _preview(admin, pid)
    assert d["outcome"] == "UNAVAILABLE"
    _probes(app).workers = [_heartbeat("trellis-image-large", vram=24)]
    assert _preview(admin, pid)["primary"] == "trellis-image-large"


def test_preview_needs_confirmed_inputs(owner: User, synced: str) -> None:
    pid = new_project(owner)
    d = _preview(owner, pid)
    assert d["outcome"] == "NEED_MORE_INPUT" and "NO_INPUT" in _codes(d["reasons"])
    assert upload_image(owner, pid, "good_front.jpg", "front").status_code == 201
    d = _preview(owner, pid)
    assert d["outcome"] == "NEED_MORE_INPUT" and "INPUTS_NOT_CONFIRMED" in _codes(d["reasons"])


def test_planned_purpose_is_unsupported(owner: User, synced: str) -> None:
    pid = _confirmed_project(owner, ("good_front.jpg", "front"))
    d = _preview(owner, pid, purpose="GAMING_REALTIME")
    assert d["outcome"] == "UNSUPPORTED" and _codes(d["reasons"]) == {"PURPOSE_NOT_AVAILABLE"}


def test_multi_view_is_never_given_to_a_single_view_engine(
    app: FastAPI, owner: User, admin: User, synced: str
) -> None:
    _enable_mock(admin)
    _probes(app).workers = [_heartbeat("mock-cube")]
    pid = _confirmed_project(owner, ("good_front.jpg", "front"), ("good_back.jpg", "back"))
    d = _preview(owner, pid)
    assert d["outcome"] == "UNSUPPORTED" and d["primary"] is None
    assert _codes(d["reasons"]) == {"MULTI_VIEW_NOT_AVAILABLE"}
    mock = next(e for e in d["excluded"] if e["model_id"] == "mock-cube")
    assert _codes(mock["reasons"]) == {"SINGLE_VIEW_ONLY"}


def test_worker_status_failure_is_reported_not_guessed(
    app: FastAPI, owner: User, admin: User, synced: str
) -> None:
    _enable_mock(admin)
    _probes(app).redis_ok = False
    pid = _confirmed_project(owner, ("good_front.jpg", "front"))
    d = _preview(owner, pid)
    assert d["outcome"] == "UNAVAILABLE"
    assert _codes(d["reasons"]) == {"WORKER_STATUS_UNAVAILABLE"}


def test_preview_is_read_only_and_open_to_members(
    app: FastAPI, mailer: MemoryMailer, owner: User, synced: str, clean_state: str
) -> None:
    pid = _confirmed_project(owner, ("good_front.jpg", "front"))
    member = make_user(app, mailer, "member@example.test")
    add_member(app, mailer, owner, member, "member")
    before = len(_audit(clean_state, ""))
    assert _preview(member, pid)["outcome"] == "UNSUPPORTED"
    assert len(_audit(clean_state, "")) == before


def test_preferred_engine_that_is_not_eligible_is_explained(
    app: FastAPI, owner: User, admin: User, synced: str
) -> None:
    _enable_mock(admin)
    _probes(app).workers = [_heartbeat("mock-cube")]
    pid = _confirmed_project(owner, ("good_front.jpg", "front"))
    d = _preview(owner, pid, preferred_model_id="trellis-image-large")
    assert d["primary"] == "mock-cube"
    assert "PREFERRED_ENGINE_NOT_ELIGIBLE" in _codes(d["warnings"])
