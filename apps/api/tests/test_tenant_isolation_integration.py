"""Tenant isolation (PB Phase 2 gate, SEC-01, FR-002).

Proves that User A cannot read, update, delete or *infer the existence of* User B's
workspace, projects, members, invitations or sessions:

1. Every request A makes against B's resources fails with 404.
2. Each of those responses is identical (apart from the request id) to the response for the
   same request with freshly generated, never-existing ids. So A learns nothing from it.
3. After all attacks B's data is unchanged and the audit log has no successful action by A.
4. Phase 4B adds jobs: their status, events, results and download links follow rule 1-3.
5. A route-coverage check fails if an endpoint with an id in its path is added without being
   added to this suite, and every non-public endpoint must reject anonymous callers.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

import psycopg
import pytest
from fastapi import FastAPI

from .apiclient import (
    FIXTURE_IMAGES,
    MemoryMailer,
    User,
    add_member,
    make_user,
    new_client,
    set_platform_admin,
    start_upload,
    sync_engines,
    upload_image,
    without_request_id,
)
from .test_engine_registry_integration import _heartbeat

pytestmark = pytest.mark.integration


@dataclass(frozen=True)
class Victim:
    user: User
    workspace_id: str
    project_id: str
    archived_project_id: str
    deleted_project_id: str
    invitation_id: str
    member_id: str
    session_id: str
    image_id: str
    upload_id: str
    thumbnail_url: str
    job_id: str


@pytest.fixture
def world(app: FastAPI, mailer: MemoryMailer, clean_state: str) -> tuple[User, Victim]:
    attacker = make_user(app, mailer, "attacker@example.test")
    b = make_user(app, mailer, "victim@example.test")
    colleague = make_user(app, mailer, "colleague@example.test")
    add_member(app, mailer, b, colleague, "member")
    ws = str(b.personal_workspace_id)

    def project(name: str) -> str:
        r = b.post("/api/v1/projects", json={"workspace_id": ws, "name": name})
        assert r.status_code == 201
        pid = r.json()["id"]
        assert isinstance(pid, str)
        return pid

    pid, archived, deleted = project("Secret"), project("Old"), project("Gone")
    image = upload_image(b, pid, "good_front.jpg", "front")
    assert image.status_code == 201, image.text
    data = (FIXTURE_IMAGES / "good_back.jpg").read_bytes()
    ticket = start_upload(b, pid, data, "image/jpeg").json()
    assert b.put(ticket["upload_url"], content=data).status_code == 204  # received, not completed
    assert b.patch(f"/api/v1/projects/{archived}", json={"status": "archived"}).status_code == 200
    assert b.delete(f"/api/v1/projects/{deleted}").status_code == 202
    r = b.post(f"/api/v1/workspaces/{ws}/invitations", json={"email": "pending@example.test"})
    assert r.status_code == 201
    sessions = b.get("/api/v1/auth/sessions").json()
    job_id = _victim_job(app, mailer, clean_state, b, pid)
    return attacker, Victim(
        user=b,
        workspace_id=ws,
        project_id=pid,
        archived_project_id=archived,
        deleted_project_id=deleted,
        invitation_id=r.json()["id"],
        member_id=str(colleague.id),
        session_id=sessions[0]["id"],
        image_id=image.json()["id"],
        upload_id=ticket["upload_id"],
        thumbnail_url=image.json()["links"]["thumbnail"],
        job_id=job_id,
    )


def _victim_job(app: FastAPI, mailer: MemoryMailer, db_url: str, b: User, pid: str) -> str:
    """Phase 4B: the victim confirms inputs and starts a (mock) job."""
    ops = make_user(app, mailer, "ops@example.test")
    set_platform_admin(db_url, ops.email)
    sync_engines(db_url)
    rev = ops.get("/api/v1/admin/engines/mock-cube").json()["revision"]
    assert (
        ops.patch(
            "/api/v1/admin/engines/mock-cube", json={"revision": rev, "enabled": True}
        ).status_code
        == 200
    )
    app.state.probes.workers = [_heartbeat("mock-cube")]
    summary = b.get(f"/api/v1/projects/{pid}/inputs").json()
    acks = [i["key"] for i in summary["issues"] if i["severity"] == "advisory"]
    r = b.post(
        f"/api/v1/projects/{pid}/inputs/confirm",
        json={"mode": "single", "acknowledged_warnings": acks},
    )
    assert r.status_code == 204, r.text
    r = b.post(
        f"/api/v1/projects/{pid}/jobs", json=JOB, headers={"Idempotency-Key": "victim-key-1"}
    )
    assert r.status_code == 201, r.text
    job_id = r.json()["id"]
    assert isinstance(job_id, str)
    return job_id


@dataclass(frozen=True)
class Attack:
    method: str
    path: str  # template with {placeholders}
    body: dict[str, Any] | None = None
    query: str = ""
    headers: dict[str, str] | None = None


JOB = {"purpose": "3D_PRINT", "structure": "SINGLE_MESH", "settings": {"longest_dimension_mm": 50}}

# Every endpoint that takes a resource id. Keep in sync with the routes (test below checks).
ATTACKS: list[Attack] = [
    Attack("GET", "/api/v1/workspaces/{workspace_id}"),
    Attack("PATCH", "/api/v1/workspaces/{workspace_id}", {"name": "pwned"}),
    Attack("GET", "/api/v1/workspaces/{workspace_id}/members"),
    Attack("PATCH", "/api/v1/workspaces/{workspace_id}/members/{user_id}", {"role": "admin"}),
    Attack("DELETE", "/api/v1/workspaces/{workspace_id}/members/{user_id}"),
    Attack("GET", "/api/v1/workspaces/{workspace_id}/invitations"),
    Attack(
        "POST", "/api/v1/workspaces/{workspace_id}/invitations", {"email": "attacker@example.test"}
    ),
    Attack("DELETE", "/api/v1/workspaces/{workspace_id}/invitations/{invitation_id}"),
    Attack("GET", "/api/v1/projects/{project_id}"),
    Attack("PATCH", "/api/v1/projects/{project_id}", {"name": "pwned"}),
    Attack("PATCH", "/api/v1/projects/{project_id}", {"status": "archived"}),
    Attack("DELETE", "/api/v1/projects/{project_id}"),
    Attack("GET", "/api/v1/projects", query="workspace_id={workspace_id}"),
    Attack("GET", "/api/v1/projects", query="workspace_id={workspace_id}&include_archived=true"),
    Attack("POST", "/api/v1/projects", {"workspace_id": "{workspace_id}", "name": "planted"}),
    Attack("DELETE", "/api/v1/auth/sessions/{session_id}"),
    # Phase 3: uploads and inputs
    Attack(
        "POST",
        "/api/v1/projects/{project_id}/uploads",
        {"content_type": "image/jpeg", "size_bytes": 1000},
    ),
    Attack("POST", "/api/v1/projects/{project_id}/uploads/{upload_id}/complete", {}),
    Attack("GET", "/api/v1/projects/{project_id}/inputs"),
    Attack("PATCH", "/api/v1/projects/{project_id}/inputs/{image_id}", {"view_role": "back"}),
    Attack("DELETE", "/api/v1/projects/{project_id}/inputs/{image_id}"),
    Attack("POST", "/api/v1/projects/{project_id}/inputs/confirm", {"mode": "single"}),
    # Phase 4: routing preview
    Attack(
        "POST",
        "/api/v1/projects/{project_id}/routing/preview",
        {"purpose": "3D_PRINT", "structure": "SINGLE_MESH"},
    ),
    # Phase 4B: jobs
    Attack(
        "POST",
        "/api/v1/projects/{project_id}/jobs",
        JOB,
        headers={"Idempotency-Key": "attacker-key-1"},
    ),
    Attack("GET", "/api/v1/projects/{project_id}/jobs"),
    Attack("GET", "/api/v1/jobs/{job_id}"),
    Attack("POST", "/api/v1/jobs/{job_id}/cancel"),
    Attack("POST", "/api/v1/jobs/{job_id}/retry"),
    Attack("GET", "/api/v1/jobs/{job_id}/result"),
]


# Capability URLs: the HMAC signature is the credential (no session). Tested below for
# "invalid signature looks the same whether or not the resource exists".
SIGNED = {
    ("PUT", "/api/v1/uploads/{upload_id}"),
    ("GET", "/api/v1/assets/{asset_id}/content"),
}


def _fill(template: Any, ids: dict[str, str]) -> Any:
    if isinstance(template, str):
        return template.format(**ids)
    if isinstance(template, dict):
        return {k: _fill(v, ids) for k, v in template.items()}
    return template


def _send(user: User, attack: Attack, ids: dict[str, str]) -> Any:
    url = _fill(attack.path, ids) + ("?" + _fill(attack.query, ids) if attack.query else "")
    body = _fill(attack.body, ids) if attack.body is not None else None
    return user.client.request(attack.method, url, json=body, headers=attack.headers)


def _victim_ids(v: Victim, project_id: str) -> dict[str, str]:
    return {
        "workspace_id": v.workspace_id,
        "project_id": project_id,
        "user_id": v.member_id,
        "invitation_id": v.invitation_id,
        "session_id": v.session_id,
        "image_id": v.image_id,
        "upload_id": v.upload_id,
        "job_id": v.job_id,
    }


def _random_ids() -> dict[str, str]:
    return {
        k: str(uuid.uuid4())
        for k in (
            "workspace_id",
            "project_id",
            "user_id",
            "invitation_id",
            "session_id",
            "image_id",
            "upload_id",
            "model_id",
            "job_id",
        )
    } | {"name": "raw_mesh"}


@pytest.mark.parametrize("which", ["project_id", "archived_project_id", "deleted_project_id"])
@pytest.mark.parametrize("attack", ATTACKS, ids=lambda a: f"{a.method} {a.path}?{a.query}")
def test_foreign_resource_is_indistinguishable_from_missing(
    world: tuple[User, Victim], attack: Attack, which: str
) -> None:
    attacker, victim = world
    real = _send(attacker, attack, _victim_ids(victim, getattr(victim, which)))
    fake = _send(attacker, attack, _random_ids())
    assert real.status_code == 404, (real.status_code, real.text)
    assert without_request_id(real) == without_request_id(fake)
    assert set(real.headers) - {"x-request-id", "content-length"} == set(fake.headers) - {
        "x-request-id",
        "content-length",
    }


def test_victim_data_unchanged_after_attacks(world: tuple[User, Victim], clean_state: str) -> None:
    attacker, victim = world
    before = _snapshot(victim)
    for attack in ATTACKS:
        for which in ("project_id", "archived_project_id", "deleted_project_id"):
            _send(attacker, attack, _victim_ids(victim, getattr(victim, which)))
    assert _snapshot(victim) == before
    assert victim.workspace_id not in {w["id"] for w in attacker.get("/api/v1/workspaces").json()}
    with psycopg.connect(clean_state) as conn:
        rows = conn.execute(
            "SELECT action FROM audit_events WHERE actor_user_id = %s AND workspace_id = %s",
            (attacker.id, victim.workspace_id),
        ).fetchall()
    assert rows == []
    # The victim's session survived the attacker's revoke attempts.
    assert victim.user.get("/api/v1/auth/me").status_code == 200


def _snapshot(v: Victim) -> dict[str, Any]:
    b = v.user
    ws = v.workspace_id
    return {
        "workspace": b.get(f"/api/v1/workspaces/{ws}").json(),
        "members": b.get(f"/api/v1/workspaces/{ws}/members").json(),
        "invitations": b.get(f"/api/v1/workspaces/{ws}/invitations").json(),
        "projects": b.get(f"/api/v1/projects?workspace_id={ws}&include_archived=true").json(),
        "sessions": len(b.get("/api/v1/auth/sessions").json()),
        "inputs": _strip_links(b.get(f"/api/v1/projects/{v.project_id}/inputs").json()),
        "job": b.get(f"/api/v1/jobs/{v.job_id}").json(),
        "jobs": b.get(f"/api/v1/projects/{v.project_id}/jobs").json(),
    }


def _strip_links(summary: dict[str, Any]) -> dict[str, Any]:
    """Signed links change with every read; compare everything else."""
    for image in summary.get("images", []):
        image.pop("links", None)
    return summary


def test_mixed_ids_cannot_cross_tenants(world: tuple[User, Victim]) -> None:
    """Own workspace id combined with a foreign member or invitation id."""
    attacker, victim = world
    own = str(attacker.personal_workspace_id)
    for method, path, body in [
        ("PATCH", f"/api/v1/workspaces/{own}/members/{victim.member_id}", {"role": "admin"}),
        ("DELETE", f"/api/v1/workspaces/{own}/members/{victim.member_id}", None),
        ("DELETE", f"/api/v1/workspaces/{own}/invitations/{victim.invitation_id}", None),
    ]:
        r = attacker.client.request(method, path, json=body)
        assert r.status_code == 404, (path, r.text)
    # Own project combined with the victim's image or upload id.
    r = attacker.post("/api/v1/projects", json={"workspace_id": own, "name": "Mine"})
    mine = r.json()["id"]
    for method, path, body in [
        ("PATCH", f"/api/v1/projects/{mine}/inputs/{victim.image_id}", {"view_role": "top"}),
        ("DELETE", f"/api/v1/projects/{mine}/inputs/{victim.image_id}", None),
        ("POST", f"/api/v1/projects/{mine}/uploads/{victim.upload_id}/complete", {}),
    ]:
        r = attacker.client.request(method, path, json=body)
        assert r.status_code == 404, (path, r.text)


def test_removed_member_loses_access_immediately(app: FastAPI, mailer: MemoryMailer) -> None:
    owner, guest = make_user(app, mailer), make_user(app, mailer)
    add_member(app, mailer, owner, guest, "member")
    ws = str(owner.personal_workspace_id)
    pid = owner.post("/api/v1/projects", json={"workspace_id": ws, "name": "P"}).json()["id"]
    assert guest.get(f"/api/v1/projects/{pid}").status_code == 200
    owner.delete(f"/api/v1/workspaces/{ws}/members/{guest.id}")
    assert guest.get(f"/api/v1/projects/{pid}").status_code == 404
    assert guest.get(f"/api/v1/projects?workspace_id={ws}").status_code == 404


# ---------------------------------------------------------------- route coverage

PUBLIC = {
    ("GET", "/api/v1/health/live"),
    ("GET", "/api/v1/health/ready"),
    ("POST", "/api/v1/auth/register"),
    ("POST", "/api/v1/auth/login"),
    ("POST", "/api/v1/auth/verify-email"),
    ("POST", "/api/v1/auth/verify-email/resend"),
    ("POST", "/api/v1/auth/password-reset/request"),
    ("POST", "/api/v1/auth/password-reset/confirm"),
}
# Authenticated endpoints that act only on the caller's own account, or take a one-time token.
SELF_ONLY = {
    ("GET", "/api/v1/auth/me"),
    ("POST", "/api/v1/auth/logout"),
    ("GET", "/api/v1/auth/sessions"),
    ("POST", "/api/v1/auth/password/change"),
    ("GET", "/api/v1/workspaces"),
    ("POST", "/api/v1/workspaces"),
    ("POST", "/api/v1/invitations/accept"),
    ("GET", "/api/v1/routing/profiles"),  # global catalogue of profiles, no tenant data
}
# Platform-admin routes (D-43). Engines are global, not tenant data: a signed-in non-admin
# gets 403 before any lookup, identical for real and made-up engine ids (tested in
# test_engine_registry_integration.py), and an anonymous caller gets 401 (tested below).
ADMIN_ONLY = {
    ("GET", "/api/v1/admin/engines"),
    ("GET", "/api/v1/admin/engines/{model_id}"),
    ("PATCH", "/api/v1/admin/engines/{model_id}"),
    ("GET", "/api/v1/admin/jobs/dead-letter"),
    ("POST", "/api/v1/admin/jobs/{job_id}/retry"),
}
# Internal worker API (D-49): a per-worker-kind bearer token, never a session cookie. Every
# call also needs the job's current lease token (tested in test_jobs_integration.py).
WORKER_ONLY = {
    ("POST", "/internal/v1/jobs/{job_id}/claim"),
    ("POST", "/internal/v1/jobs/{job_id}/heartbeat"),
    ("POST", "/internal/v1/jobs/{job_id}/progress"),
    ("PUT", "/internal/v1/jobs/{job_id}/artifacts/{name}"),
    ("POST", "/internal/v1/jobs/{job_id}/complete"),
    ("POST", "/internal/v1/jobs/{job_id}/fail"),
}


def _routes(app: FastAPI) -> set[tuple[str, str]]:
    return {
        (method.upper(), path) for path, ops in app.openapi()["paths"].items() for method in ops
    }


def test_every_route_is_classified(app: FastAPI) -> None:
    covered = {(a.method, a.path) for a in ATTACKS}
    unclassified = _routes(app) - PUBLIC - SELF_ONLY - SIGNED - ADMIN_ONLY - WORKER_ONLY - covered
    assert not unclassified, (
        f"add these routes to the tenant isolation suite: {sorted(unclassified)}"
    )


def test_every_non_public_route_requires_a_session(app: FastAPI) -> None:
    anonymous = new_client(app)
    ids = _random_ids()
    for method, path in sorted(_routes(app) - PUBLIC - SIGNED):
        r = anonymous.request(method, _fill(path, ids), json={})
        assert r.status_code == 401, (method, path, r.status_code)


def test_admin_routes_refuse_the_attacker(world: tuple[User, Victim]) -> None:
    attacker, _ = world
    for method, path in sorted(ADMIN_ONLY):
        r = attacker.client.request(
            method, path.format(model_id="mock-cube", job_id=uuid.uuid4()), json={}
        )
        assert r.status_code == 403, (method, path, r.text)


def test_worker_routes_refuse_sessions(world: tuple[User, Victim]) -> None:
    """Neither the attacker's nor the owner's session cookie is a worker credential."""
    attacker, victim = world
    for client in (attacker.client, victim.user.client):
        for method, path in sorted(WORKER_ONLY):
            url = path.format(job_id=victim.job_id, name="raw_mesh")
            r = client.request(method, url, json={})
            assert r.status_code == 401, (method, path, r.text)
            assert r.json()["error"]["code"] == "WORKER_AUTH_REQUIRED"


def test_signed_routes_reject_unsigned_or_forged_requests_uniformly(
    app: FastAPI, world: tuple[User, Victim]
) -> None:
    """Without a valid signature, a real resource and a made-up one answer identically, and
    a session (even the owner's) does not substitute for the signature."""
    attacker, victim = world
    real_asset = victim.thumbnail_url.split("/api/v1/assets/")[1].split("/")[0]
    forged = "expires=9999999999&signature=" + "0" * 64
    anonymous = new_client(app)
    for client in (anonymous, attacker.client, victim.user.client):
        for real, fake in [
            (f"/api/v1/assets/{real_asset}/content", f"/api/v1/assets/{uuid.uuid4()}/content"),
            (f"/api/v1/uploads/{victim.upload_id}", f"/api/v1/uploads/{uuid.uuid4()}"),
        ]:
            method = "GET" if "assets" in real else "PUT"
            r1 = client.request(method, f"{real}?{forged}", content=b"x")
            r2 = client.request(method, f"{fake}?{forged}", content=b"x")
            assert r1.status_code == r2.status_code == 403, (real, r1.text)
            assert without_request_id(r1) == without_request_id(r2)
            r3 = client.request(method, real, content=b"x")  # no signature at all
            assert r3.status_code == 422
