"""Phase 4B: job orchestration and the mock vertical slice, end to end.

Real API, real PostgreSQL and Redis, and the real worker code (inference handler with the
mock-cube adapter, geometry handler with trimesh) driven in-process through the internal
HTTP API. Nothing needs a GPU.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import psycopg
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from redis import Redis
from sqlalchemy.orm import Session

from image2mesh_api.config import Settings
from image2mesh_api.db import make_engine, utcnow
from image2mesh_api.modules.jobs import service as jobs
from image2mesh_api.modules.jobs.sweeper import SweepResult, sweep
from image2mesh_common.dev_credentials import DEV_GEOMETRY_WORKER_TOKEN, DEV_INFERENCE_WORKER_TOKEN
from image2mesh_common.job_client import (
    Handler,
    JobApi,
    JobContext,
    WorkerConfig,
    WorkError,
    process,
)
from image2mesh_contracts import (
    ClaimRequest,
    CompleteBody,
    JobDispatch,
    WorkStage,
    queue_name,
)
from image2mesh_geometry import jobs as geometry_jobs
from image2mesh_geometry.stl_check import read_binary_stl
from image2mesh_inference.adapters.base import AdapterFailure, GenerationRequest, RawMesh
from image2mesh_inference.adapters.mock_cube import MockCubeAdapter
from image2mesh_inference.jobs import make_handler
from image2mesh_inference.registry import build_adapters

from .apiclient import (
    MemoryMailer,
    User,
    error_code,
    make_user,
    new_client,
    new_project,
    set_platform_admin,
    sync_engines,
    upload_image,
)
from .conftest import FakeProbes
from .test_engine_registry_integration import _heartbeat

pytestmark = pytest.mark.integration

ROUTE = {"purpose": "3D_PRINT", "structure": "SINGLE_MESH"}
JOB = {**ROUTE, "settings": {"longest_dimension_mm": 50}}
BASE = "http://testserver"


@pytest.fixture
def app_overrides() -> dict[str, object]:
    # No waiting between retries in tests; two attempts per stage.
    return {"job_retry_base_seconds": 0, "job_retry_max_seconds": 0, "job_max_attempts": 2}


@pytest.fixture
def owner(app: FastAPI, mailer: MemoryMailer) -> User:
    return make_user(app, mailer, "owner@example.test")


@pytest.fixture
def admin(app: FastAPI, mailer: MemoryMailer, clean_state: str) -> User:
    user = make_user(app, mailer, "ops@example.test")
    set_platform_admin(clean_state, user.email)
    return user


@pytest.fixture
def ready(app: FastAPI, admin: User, clean_state: str) -> str:
    """Engine catalogue synced, mock enabled, and an inference worker advertising it."""
    sync_engines(clean_state)
    rev = admin.get("/api/v1/admin/engines/mock-cube").json()["revision"]
    r = admin.patch("/api/v1/admin/engines/mock-cube", json={"revision": rev, "enabled": True})
    assert r.status_code == 200, r.text
    probes = app.state.probes
    assert isinstance(probes, FakeProbes)
    probes.workers = [_heartbeat("mock-cube")]
    return clean_state


@pytest.fixture
def redis() -> Iterator[Redis]:
    import os  # noqa: PLC0415 - integration-only

    client = Redis.from_url(os.environ["REDIS_URL"])
    yield client
    client.close()


def _transport(app: FastAPI) -> Any:
    tc = TestClient(app, raise_server_exceptions=False)

    def send(
        method: str, url: str, headers: dict[str, str], body: bytes | None
    ) -> tuple[int, bytes]:
        r = tc.request(method, url, headers=headers, content=body)
        return r.status_code, r.content

    return send


def inference_api(app: FastAPI) -> JobApi:
    return JobApi(BASE, DEV_INFERENCE_WORKER_TOKEN, _transport(app))


def geometry_api(app: FastAPI) -> JobApi:
    return JobApi(BASE, DEV_GEOMETRY_WORKER_TOKEN, _transport(app))


INFERENCE = WorkerConfig(WorkStage.INFERENCE, "inference-test-1", ("mock-cube",))
GEOMETRY = WorkerConfig(WorkStage.GEOMETRY, "geometry-test-1")


def _pop(redis: Redis, stage: WorkStage) -> JobDispatch:
    queue = queue_name(stage, "mock-cube" if stage is WorkStage.INFERENCE else None)
    raw = redis.rpop(queue)
    assert raw is not None, f"nothing dispatched on {queue}"
    assert isinstance(raw, bytes)
    return JobDispatch.model_validate_json(raw)


def run_inference(app: FastAPI, redis: Redis, handler: Handler | None = None) -> str:
    handler = handler or make_handler(build_adapters("development", ["mock-cube"]))
    return process(inference_api(app), _pop(redis, WorkStage.INFERENCE), INFERENCE, handler)


def run_geometry(app: FastAPI, redis: Redis) -> str:
    return process(
        geometry_api(app), _pop(redis, WorkStage.GEOMETRY), GEOMETRY, geometry_jobs.handle
    )


def confirmed_project(user: User) -> str:
    pid = new_project(user)
    assert upload_image(user, pid, "good_front.jpg", "front").status_code == 201
    summary = user.get(f"/api/v1/projects/{pid}/inputs").json()
    acks = [i["key"] for i in summary["issues"] if i["severity"] == "advisory"]
    r = user.post(
        f"/api/v1/projects/{pid}/inputs/confirm",
        json={"mode": "single", "acknowledged_warnings": acks},
    )
    assert r.status_code == 204, r.text
    return pid


def submit(user: User, pid: str, key: str | None = None, body: dict[str, Any] | None = None) -> Any:
    return user.post(
        f"/api/v1/projects/{pid}/jobs",
        json=body or JOB,
        headers={"Idempotency-Key": key or uuid.uuid4().hex},
    )


def job(user: User, job_id: str) -> dict[str, Any]:
    r = user.get(f"/api/v1/jobs/{job_id}")
    assert r.status_code == 200, r.text
    out: dict[str, Any] = r.json()
    return out


def _sql(db_url: str, query: str, *args: object) -> list[tuple[Any, ...]]:
    with psycopg.connect(db_url, autocommit=True) as conn:
        cur = conn.execute(query, args)
        return cur.fetchall() if cur.description else []


def _expire_lease(db_url: str, job_id: str) -> None:
    """Simulate a crashed worker: its lease runs out without a heartbeat."""
    _sql(
        db_url,
        "UPDATE jobs SET lease_expires_at = now() - interval '1 second' WHERE id = %s",
        job_id,
    )


def _sweep(app: FastAPI) -> SweepResult:
    settings: Settings = app.state.settings
    engine = make_engine(settings.database_url.get_secret_value())
    try:
        with Session(engine) as db:
            out = jobs.Outbox()
            result = sweep(db, settings, utcnow(), out)
            db.commit()
        app.state.dispatcher.send(out.dispatches)
        return result
    finally:
        engine.dispose()


def _claim(app: FastAPI, job_id: str, worker: str = "crashing-worker") -> str:
    claim = inference_api(app).claim(
        job_id, ClaimRequest(stage=WorkStage.INFERENCE, worker_id=worker, adapters=("mock-cube",))
    )
    return claim.lease_token


# =========================================================================== the slice


def _check_files(app: FastAPI, db_url: str, result: dict[str, Any], jid: str) -> None:
    # Download with only the signed link (no cookie), then reopen independently.
    anonymous = new_client(app)
    stl = anonymous.get(result["print_stl_url"])
    assert stl.status_code == 200
    assert stl.headers["content-disposition"] == f'attachment; filename="image2mesh-{jid}.stl"'
    assert len(stl.content) == result["print_stl_bytes"]
    path = Path(app.state.settings.storage_dir) / "reopen.stl"
    path.write_bytes(stl.content)
    facts = read_binary_stl(path)
    assert facts.triangles == 12 and facts.all_finite and facts.zero_area == 0
    assert all(abs(e - 50) < 1e-3 for e in facts.extent)
    glb = anonymous.get(result["preview_glb_url"])
    assert glb.status_code == 200 and glb.content[:4] == b"glTF"

    # The raw model output is kept, unchanged, beside the derived files.
    kinds = _sql(db_url, "SELECT kind, status FROM assets WHERE job_id = %s ORDER BY kind", jid)
    assert kinds == [("preview_glb", "stored"), ("print_stl", "stored"), ("raw_mesh", "stored")]
    raw = _sql(db_url, "SELECT storage_key FROM assets WHERE job_id = %s AND kind='raw_mesh'", jid)
    raw_text = (Path(app.state.settings.storage_dir) / raw[0][0]).read_text()
    lines = raw_text.splitlines()
    assert "unmodified" in lines[0]  # model units, before scaling and repair
    assert sum(ln.startswith("v ") for ln in lines) == 8
    assert sum(ln.startswith("f ") for ln in lines) == 12


def test_mock_vertical_slice(app: FastAPI, owner: User, ready: str, redis: Redis) -> None:
    pid = confirmed_project(owner)
    key = uuid.uuid4().hex
    r = submit(owner, pid, key)
    assert r.status_code == 201, r.text
    created = r.json()
    jid = created["id"]
    assert created["status"] == "QUEUED" and created["model_id"] == "mock-cube"
    assert created["is_mock"] is True and created["model_version"] is None
    assert [e["to_status"] for e in created["events"]] == ["CREATED", "INPUT_VALIDATION", "QUEUED"]
    assert "MOCK_ENGINE" in {w["code"] for w in created["route_warnings"]}

    # Idempotency: the same key and body answers with the same job; a new body is refused.
    again = submit(owner, pid, key)
    assert again.status_code == 200 and again.json()["id"] == jid
    other = submit(owner, pid, key, {**JOB, "settings": {"longest_dimension_mm": 80}})
    assert other.status_code == 409 and error_code(other) == "IDEMPOTENCY_KEY_REUSED"
    assert redis.llen(queue_name(WorkStage.INFERENCE, "mock-cube")) == 1  # dispatched once

    # A fresh browser session (a "refresh") sees the same persisted state.
    assert job(owner, jid)["status"] == "QUEUED"

    assert run_inference(app, redis) == "completed"
    state = job(owner, jid)
    assert state["status"] == "GEOMETRY_PROCESSING" and state["stage"] == "geometry"
    assert state["model_version"] == MockCubeAdapter().metadata().version
    prov = owner.get(f"/api/v1/jobs/{jid}/result").json()["provenance"]
    assert prov["model_id"] == "mock-cube" and prov["is_mock"] is True
    assert prov["license_id"] == "internal-test-fixture" and prov["seed"] is not None
    assert len(prov["input_sha256"]) == 1 and prov["raw_faces"] == 12
    assert prov["vram_peak_gb"] is None and prov["checkpoint_sha256"] is None  # nothing invented
    raw_sha = _sql(ready, "SELECT sha256 FROM assets WHERE job_id = %s AND kind = 'raw_mesh'", jid)
    assert raw_sha == [(prov["raw_mesh_sha256"],)]

    assert run_geometry(app, redis) == "completed"
    done = job(owner, jid)
    assert done["status"] == "SUCCEEDED" and done["finished_at"] is not None
    assert [(e["to_status"], e["code"]) for e in done["events"]] == [
        ("CREATED", "REQUESTED"),
        ("INPUT_VALIDATION", None),
        ("QUEUED", None),
        ("INFERENCE_RUNNING", "CLAIMED"),
        ("GEOMETRY_PROCESSING", "INFERENCE_DONE"),
        ("GEOMETRY_PROCESSING", "CLAIMED"),  # queued for geometry, then taken by a worker
        ("QUALITY_CHECK", None),
        ("EXPORTING", None),
        ("SUCCEEDED", "COMPLETED"),
    ]
    assert [e["seq"] for e in done["events"]] == list(range(1, 10))

    result = owner.get(f"/api/v1/jobs/{jid}/result").json()
    report = result["report"]
    assert report["passed"] is True and report["gate"] == "print-strict-1"
    assert report["watertight"] and report["winding_consistent"] and report["units"] == "mm"
    assert report["bounds_mm"] == [50.0, 50.0, 50.0]
    assert {c["code"] for c in report["checks"]} >= {"WATERTIGHT", "DIMENSIONS", "STL_REOPEN"}
    assert all(c["status"] == "pass" for c in report["checks"])
    assert "score" not in report  # measurements only
    assert result["is_mock"] is True and any("mock" in n for n in result["notes"])
    assert any("geometry only" in n for n in result["notes"])

    _check_files(app, ready, result, jid)

    audit = _sql(ready, "SELECT action FROM audit_events WHERE target_id = %s", jid)
    assert ("job.created",) in audit


def test_worker_crash_is_recovered_by_the_sweeper(
    app: FastAPI, owner: User, ready: str, redis: Redis
) -> None:
    pid = confirmed_project(owner)
    jid = submit(owner, pid).json()["id"]
    _pop(redis, WorkStage.INFERENCE)
    stale = _claim(app, jid)  # the worker takes the job, then "crashes"
    assert job(owner, jid)["status"] == "INFERENCE_RUNNING"

    _expire_lease(ready, jid)
    result = _sweep(app)
    assert result.leases_recovered == 1 and result.redispatched == 1
    state = job(owner, jid)
    assert state["status"] == "QUEUED" and state["stage_attempts"] == 1
    assert state["events"][-1]["code"] == "RETRY_SCHEDULED"

    # The crashed worker comes back: its lease is gone and it cannot touch the job.
    api = inference_api(app)
    with pytest.raises(Exception, match="LEASE_LOST"):
        api.heartbeat(jid, stale)

    assert run_inference(app, redis) == "completed"
    assert run_geometry(app, redis) == "completed"
    done = job(owner, jid)
    assert done["status"] == "SUCCEEDED"
    rows = _sql(ready, "SELECT total_attempts FROM jobs WHERE id = %s", jid)
    assert rows == [(3,)]  # two inference attempts + one geometry attempt


def test_attempts_run_out_into_the_dead_letter_queue(
    app: FastAPI, owner: User, admin: User, ready: str, redis: Redis
) -> None:
    pid = confirmed_project(owner)
    jid = submit(owner, pid).json()["id"]
    for _ in range(2):  # max_attempts = 2
        _claim(app, jid)
        _expire_lease(ready, jid)
        _sweep(app)
    state = job(owner, jid)
    assert state["status"] == "FAILED" and state["dead_lettered"] is True
    assert state["error"]["code"] == "LEASE_EXPIRED" and state["can_retry"] is True

    dlq = admin.get("/api/v1/admin/jobs/dead-letter")
    assert dlq.status_code == 200 and [j["id"] for j in dlq.json()["items"]] == [jid]
    assert owner.get("/api/v1/admin/jobs/dead-letter").status_code == 403

    r = admin.post(f"/api/v1/admin/jobs/{jid}/retry")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "QUEUED" and r.json()["dead_lettered"] is False
    assert r.json()["retry_count"] == 1
    assert admin.post(f"/api/v1/admin/jobs/{jid}/retry").status_code == 409
    audit = _sql(ready, "SELECT details->>'via' FROM audit_events WHERE action = 'job.retried'")
    assert audit == [("admin",)]


class OpenBoxAdapter(MockCubeAdapter):
    """The mock cube with one triangle missing: not watertight, so not printable."""

    def normalize_output(self, raw: object) -> RawMesh:
        mesh = super().normalize_output(raw)
        return RawMesh(vertices=mesh.vertices, faces=mesh.faces[:-1])


def test_failed_print_gate_never_offers_an_stl(
    app: FastAPI, owner: User, ready: str, redis: Redis
) -> None:
    pid = confirmed_project(owner)
    jid = submit(owner, pid).json()["id"]
    handler = make_handler({"mock-cube": OpenBoxAdapter()})
    assert run_inference(app, redis, handler) == "completed"
    assert run_geometry(app, redis) == "completed"  # the stage ran; the gate said no

    state = job(owner, jid)
    assert state["status"] == "FAILED" and state["error"]["code"] == "PRINT_GATE_FAILED"
    assert "WATERTIGHT" in state["error"]["message"]
    assert state["can_retry"] is False and state["dead_lettered"] is False
    result = owner.get(f"/api/v1/jobs/{jid}/result").json()
    assert result["report"]["passed"] is False
    assert result["print_stl_url"] is None and result["preview_glb_url"] is None
    assert {c["code"] for c in result["report"]["checks"] if c["status"] == "fail"} == {
        "WATERTIGHT"
    }
    assert _sql(
        ready, "SELECT count(*) FROM assets WHERE job_id = %s AND kind = 'print_stl'", jid
    ) == [(0,)]
    r = owner.post(f"/api/v1/jobs/{jid}/retry")
    assert r.status_code == 409 and error_code(r) == "JOB_NOT_RETRYABLE"


def test_cancel_stops_the_job_and_workers_drop_it(
    app: FastAPI, owner: User, ready: str, redis: Redis
) -> None:
    pid = confirmed_project(owner)
    jid = submit(owner, pid).json()["id"]
    r = owner.post(f"/api/v1/jobs/{jid}/cancel")
    assert r.status_code == 200 and r.json()["status"] == "CANCELLED"
    assert run_inference(app, redis) == "skipped:JOB_NOT_ACTIVE"
    again = owner.post(f"/api/v1/jobs/{jid}/cancel")
    assert again.status_code == 409 and error_code(again) == "JOB_FINISHED"


def test_cancel_during_a_stage_makes_the_worker_drop_its_result(
    app: FastAPI, owner: User, ready: str, redis: Redis
) -> None:
    pid = confirmed_project(owner)
    jid = submit(owner, pid).json()["id"]
    token = _claim(app, jid)
    assert owner.post(f"/api/v1/jobs/{jid}/cancel").status_code == 200
    with pytest.raises(Exception, match="JOB_NOT_ACTIVE"):
        inference_api(app).heartbeat(jid, token)


def test_deleted_project_cancels_its_jobs(
    app: FastAPI, owner: User, ready: str, redis: Redis
) -> None:
    pid = confirmed_project(owner)
    jid = submit(owner, pid).json()["id"]
    assert owner.delete(f"/api/v1/projects/{pid}").status_code == 202
    assert owner.get(f"/api/v1/jobs/{jid}").status_code == 404
    assert _sweep(app).cancelled == 1
    rows = _sql(ready, "SELECT status FROM jobs WHERE id = %s", jid)
    assert rows == [("CANCELLED",)]
    codes = _sql(ready, "SELECT code FROM job_events WHERE job_id = %s ORDER BY seq", jid)
    assert codes[-1] == ("PROJECT_DELETED",)
    assert run_inference(app, redis) == "skipped:JOB_NOT_ACTIVE"


def test_lost_dispatch_is_resent_from_postgres(
    app: FastAPI, owner: User, ready: str, redis: Redis
) -> None:
    pid = confirmed_project(owner)
    jid = submit(owner, pid).json()["id"]
    redis.delete(queue_name(WorkStage.INFERENCE, "mock-cube"))  # the message is lost
    assert _sweep(app).redispatched == 0  # not due yet
    _sql(ready, "UPDATE jobs SET dispatched_at = now() - interval '1 hour' WHERE id = %s", jid)
    assert _sweep(app).redispatched == 1
    assert run_inference(app, redis) == "completed"
    # Duplicate dispatches are harmless: the second claim is refused.
    app.state.dispatcher.send(
        [
            jobs.Dispatch(
                queue_name(WorkStage.GEOMETRY), JobDispatch(job_id=jid, stage=WorkStage.GEOMETRY)
            )
        ]
    )
    assert run_geometry(app, redis) == "completed"
    assert run_geometry(app, redis).startswith("skipped:")


def test_workspace_concurrency_limit(app: FastAPI, owner: User, ready: str) -> None:
    pid = confirmed_project(owner)
    for _ in range(3):
        assert submit(owner, pid).status_code == 201
    r = submit(owner, pid)
    assert r.status_code == 409 and error_code(r) == "TOO_MANY_ACTIVE_JOBS"


def test_job_needs_a_routable_engine_and_confirmed_inputs(
    app: FastAPI, owner: User, admin: User, ready: str
) -> None:
    unconfirmed = new_project(owner)
    r = submit(owner, unconfirmed)
    assert r.status_code == 409 and error_code(r) == "ROUTE_NOT_AVAILABLE"
    pid = confirmed_project(owner)
    rev = admin.get("/api/v1/admin/engines/mock-cube").json()["revision"]
    admin.patch("/api/v1/admin/engines/mock-cube", json={"revision": rev, "enabled": False})
    r = submit(owner, pid)
    assert r.status_code == 409 and error_code(r) == "ROUTE_NOT_AVAILABLE"
    assert (
        submit(owner, pid, body={**ROUTE, "settings": {"longest_dimension_mm": 0}}).status_code
        == 422
    )
    r = owner.post(f"/api/v1/projects/{pid}/jobs", json=JOB)  # no Idempotency-Key
    assert r.status_code == 422


# =========================================================================== internal API


def test_internal_api_needs_the_right_worker_credential(
    app: FastAPI, owner: User, ready: str
) -> None:
    pid = confirmed_project(owner)
    jid = submit(owner, pid).json()["id"]
    body = {"stage": "inference", "worker_id": "w", "adapters": ["mock-cube"]}
    # A signed-in user's cookie is not a worker credential.
    r = owner.post(f"/internal/v1/jobs/{jid}/claim", json=body)
    assert r.status_code == 401 and error_code(r) == "WORKER_AUTH_REQUIRED"
    anon = new_client(app)
    bad = anon.post(
        f"/internal/v1/jobs/{jid}/claim", json=body, headers={"Authorization": "Bearer nope"}
    )
    assert bad.status_code == 401
    # The geometry credential cannot take inference work.
    wrong = anon.post(
        f"/internal/v1/jobs/{jid}/claim",
        json=body,
        headers={"Authorization": f"Bearer {DEV_GEOMETRY_WORKER_TOKEN}"},
    )
    assert wrong.status_code == 409 and error_code(wrong) == "WRONG_STAGE"


def test_leases_guard_every_worker_call(app: FastAPI, owner: User, ready: str) -> None:
    pid = confirmed_project(owner)
    jid = submit(owner, pid).json()["id"]
    token = _claim(app, jid)
    anon = new_client(app)
    auth = {"Authorization": f"Bearer {DEV_INFERENCE_WORKER_TOKEN}"}

    second = anon.post(
        f"/internal/v1/jobs/{jid}/claim",
        json={"stage": "inference", "worker_id": "w2", "adapters": ["mock-cube"]},
        headers=auth,
    )
    assert second.status_code == 409 and error_code(second) == "JOB_ALREADY_CLAIMED"
    forged = anon.post(
        f"/internal/v1/jobs/{jid}/heartbeat", json={"lease_token": "x" * 43}, headers=auth
    )
    assert forged.status_code == 409 and error_code(forged) == "LEASE_LOST"
    wrong_kind = anon.put(
        f"/internal/v1/jobs/{jid}/artifacts/print_stl",
        content=b"\0" * 84,
        headers={**auth, "X-Lease-Token": token},
    )
    assert wrong_kind.status_code == 422 and error_code(wrong_kind) == "ARTIFACT_INVALID"
    stl = b"\0" * 80 + (1).to_bytes(4, "little") + b"\0" * 50
    not_allowed = anon.put(
        f"/internal/v1/jobs/{jid}/artifacts/print_stl",
        content=stl,
        headers={**auth, "X-Lease-Token": token},
    )
    assert not_allowed.status_code == 409 and error_code(not_allowed) == "ARTIFACT_NOT_ALLOWED"
    early = anon.post(
        f"/internal/v1/jobs/{jid}/complete",
        json={"lease_token": token, "provenance": None},
        headers=auth,
    )
    assert early.status_code == 422 and error_code(early) == "INCOMPLETE_RESULT"


def test_job_events_are_append_only(app: FastAPI, owner: User, ready: str) -> None:
    pid = confirmed_project(owner)
    jid = submit(owner, pid).json()["id"]
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        _sql(ready, "UPDATE job_events SET code = 'X' WHERE job_id = %s", jid)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        _sql(ready, "DELETE FROM job_events WHERE job_id = %s", jid)


def _tampering(field: str, value: object) -> Handler:
    inner = make_handler(build_adapters("development", ["mock-cube"]))

    def handle(ctx: JobContext) -> CompleteBody:
        body = inner(ctx)
        assert body.provenance is not None
        return body.model_copy(
            update={"provenance": body.provenance.model_copy(update={field: value})}
        )

    return handle


@pytest.mark.parametrize(
    ("field", "value"), [("input_sha256", ("f" * 64,)), ("raw_mesh_sha256", "e" * 64)]
)
def test_provenance_must_match_inputs_and_output(
    app: FastAPI, owner: User, ready: str, redis: Redis, field: str, value: object
) -> None:
    jid = submit(owner, confirmed_project(owner)).json()["id"]
    assert run_inference(app, redis, _tampering(field, value)) == "completed"
    state = job(owner, jid)
    assert state["status"] == "FAILED" and state["error"]["code"] == "PROVENANCE_MISMATCH"
    assert owner.get(f"/api/v1/jobs/{jid}/result").json()["provenance"] is None


class GpuOomAdapter(MockCubeAdapter):
    def generate(self, request: GenerationRequest) -> object:
        raise AdapterFailure("GPU_OUT_OF_MEMORY", "The GPU ran out of memory.", retryable=False)


def test_gpu_out_of_memory_fails_without_burning_retries(
    app: FastAPI, owner: User, ready: str, redis: Redis
) -> None:
    jid = submit(owner, confirmed_project(owner)).json()["id"]
    assert run_inference(app, redis, make_handler({"mock-cube": GpuOomAdapter()})) == (
        "failed:GPU_OUT_OF_MEMORY"
    )
    state = job(owner, jid)
    assert state["status"] == "FAILED" and state["error"]["code"] == "GPU_OUT_OF_MEMORY"
    assert state["dead_lettered"] is False and state["can_retry"] is True
    assert _sql(ready, "SELECT count(*) FROM assets WHERE job_id = %s", jid) == [(0,)]


def test_failed_geometry_stage_reuses_the_raw_inference_output(
    app: FastAPI, owner: User, ready: str, redis: Redis
) -> None:
    jid = submit(owner, confirmed_project(owner)).json()["id"]
    assert run_inference(app, redis) == "completed"
    raw_before = _sql(
        ready, "SELECT id, sha256 FROM assets WHERE job_id = %s AND kind = 'raw_mesh'", jid
    )

    def crash(ctx: JobContext) -> CompleteBody:
        raise WorkError("GEOMETRY_CRASHED", "Geometry worker failed.", retryable=True)

    dispatch = _pop(redis, WorkStage.GEOMETRY)
    assert process(geometry_api(app), dispatch, GEOMETRY, crash) == "failed:GEOMETRY_CRASHED"
    assert job(owner, jid)["status"] == "GEOMETRY_PROCESSING"  # retried in the same stage
    assert redis.llen(queue_name(WorkStage.INFERENCE, "mock-cube")) == 0  # no new inference

    assert _sweep(app).redispatched == 1  # the retry is due now (zero backoff in tests)
    assert redis.llen(queue_name(WorkStage.INFERENCE, "mock-cube")) == 0
    assert run_geometry(app, redis) == "completed"
    done = job(owner, jid)
    assert done["status"] == "SUCCEEDED"
    assert [e["to_status"] for e in done["events"]].count("INFERENCE_RUNNING") == 1
    raw_after = _sql(
        ready, "SELECT id, sha256 FROM assets WHERE job_id = %s AND kind = 'raw_mesh'", jid
    )
    assert raw_after == raw_before
