"""Roles, membership, invitations and project lifecycle (FR-002, FR-003, FR-018)."""

from __future__ import annotations

import psycopg
import pytest
from fastapi import FastAPI

from .apiclient import MemoryMailer, User, add_member, error_code, make_user

pytestmark = pytest.mark.integration


@pytest.fixture
def team(app: FastAPI, mailer: MemoryMailer) -> dict[str, User]:
    """owner's personal workspace with one admin and one member."""
    owner, admin, member = (make_user(app, mailer) for _ in range(3))
    add_member(app, mailer, owner, admin, "admin")
    add_member(app, mailer, owner, member, "member")
    return {"owner": owner, "admin": admin, "member": member}


def _ws(team: dict[str, User]) -> str:
    return str(team["owner"].personal_workspace_id)


def _project(user: User, ws: str, name: str = "Chair") -> str:
    r = user.post("/api/v1/projects", json={"workspace_id": ws, "name": name})
    assert r.status_code == 201, r.text
    pid = r.json()["id"]
    assert isinstance(pid, str)
    return pid


# ---------------------------------------------------------------- workspaces and roles


def test_members_listing_and_roles(team: dict[str, User]) -> None:
    for user in team.values():
        members = user.get(f"/api/v1/workspaces/{_ws(team)}/members").json()
        assert sorted(m["role"] for m in members) == ["admin", "member", "owner"]
        workspaces = {w["id"]: w["role"] for w in user.get("/api/v1/workspaces").json()}
        assert len(workspaces) == 2 or user is team["owner"]


@pytest.mark.parametrize(("role", "status"), [("owner", 200), ("admin", 200), ("member", 403)])
def test_rename_workspace_by_role(team: dict[str, User], role: str, status: int) -> None:
    r = team[role].patch(f"/api/v1/workspaces/{_ws(team)}", json={"name": "  Studio   A "})
    assert r.status_code == status
    if status == 200:
        assert r.json()["name"] == "Studio A"
    else:
        assert error_code(r) == "FORBIDDEN"


def test_create_workspace_makes_caller_owner(app: FastAPI, mailer: MemoryMailer) -> None:
    user = make_user(app, mailer)
    r = user.post("/api/v1/workspaces", json={"name": "Second"})
    assert r.status_code == 201 and r.json()["role"] == "owner"
    assert user.post("/api/v1/workspaces", json={"name": "   "}).status_code == 422


def test_invitation_rules(app: FastAPI, mailer: MemoryMailer, team: dict[str, User]) -> None:
    ws = _ws(team)
    outsider = make_user(app, mailer)
    # Member cannot invite; admin cannot invite admins; owner can.
    r = team["member"].post(f"/api/v1/workspaces/{ws}/invitations", json={"email": outsider.email})
    assert r.status_code == 403
    r = team["admin"].post(
        f"/api/v1/workspaces/{ws}/invitations", json={"email": outsider.email, "role": "admin"}
    )
    assert r.status_code == 403
    r = team["admin"].post(
        f"/api/v1/workspaces/{ws}/invitations", json={"email": team["member"].email}
    )
    assert r.status_code == 409 and error_code(r) == "ALREADY_MEMBER"
    r = team["owner"].post(
        f"/api/v1/workspaces/{ws}/invitations", json={"email": outsider.email, "role": "owner"}
    )
    assert r.status_code == 422  # owner is never invitable

    r = team["admin"].post(f"/api/v1/workspaces/{ws}/invitations", json={"email": outsider.email})
    assert r.status_code == 201
    token = mailer.token(outsider.email, "workspace_invitation")
    # Someone else cannot use the link: same answer as a made-up token.
    thief = make_user(app, mailer)
    r = thief.post("/api/v1/invitations/accept", json={"token": token})
    assert r.status_code == 400 and error_code(r) == "INVALID_TOKEN"
    assert outsider.post("/api/v1/invitations/accept", json={"token": token}).status_code == 200
    # Single use.
    assert outsider.post("/api/v1/invitations/accept", json={"token": token}).status_code == 400


def test_invitation_revoke_and_reinvite(
    app: FastAPI, mailer: MemoryMailer, team: dict[str, User]
) -> None:
    ws = _ws(team)
    invitee = make_user(app, mailer)
    team["owner"].post(f"/api/v1/workspaces/{ws}/invitations", json={"email": invitee.email})
    first = mailer.token(invitee.email, "workspace_invitation")
    team["owner"].post(f"/api/v1/workspaces/{ws}/invitations", json={"email": invitee.email})
    second = mailer.token(invitee.email, "workspace_invitation")
    pending = team["owner"].get(f"/api/v1/workspaces/{ws}/invitations").json()
    assert len(pending) == 1  # the re-invite replaced the first one
    assert invitee.post("/api/v1/invitations/accept", json={"token": first}).status_code == 400
    assert team["member"].get(f"/api/v1/workspaces/{ws}/invitations").status_code == 403
    r = team["owner"].delete(f"/api/v1/workspaces/{ws}/invitations/{pending[0]['id']}")
    assert r.status_code == 204
    assert invitee.post("/api/v1/invitations/accept", json={"token": second}).status_code == 400


def test_role_changes(team: dict[str, User]) -> None:
    ws = _ws(team)
    member_id, admin_id, owner_id = (team[r].id for r in ("member", "admin", "owner"))
    # Only the owner changes roles.
    r = team["admin"].patch(f"/api/v1/workspaces/{ws}/members/{member_id}", json={"role": "admin"})
    assert r.status_code == 403
    r = team["owner"].patch(f"/api/v1/workspaces/{ws}/members/{member_id}", json={"role": "admin"})
    assert r.status_code == 200 and r.json()["role"] == "admin"
    r = team["owner"].patch(f"/api/v1/workspaces/{ws}/members/{admin_id}", json={"role": "member"})
    assert r.status_code == 200
    # The owner role can neither be granted nor taken away.
    r = team["owner"].patch(f"/api/v1/workspaces/{ws}/members/{owner_id}", json={"role": "admin"})
    assert r.status_code == 409 and error_code(r) == "OWNER_ROLE_IMMUTABLE"
    r = team["owner"].patch(f"/api/v1/workspaces/{ws}/members/{member_id}", json={"role": "owner"})
    assert r.status_code == 422


def test_member_removal_rules(team: dict[str, User]) -> None:
    ws = _ws(team)
    owner, admin, member = team["owner"], team["admin"], team["member"]
    assert member.delete(f"/api/v1/workspaces/{ws}/members/{admin.id}").status_code == 403
    assert admin.delete(f"/api/v1/workspaces/{ws}/members/{owner.id}").status_code == 409
    r = owner.delete(f"/api/v1/workspaces/{ws}/members/{owner.id}")
    assert r.status_code == 409 and error_code(r) == "OWNER_CANNOT_LEAVE"
    # Admin removes the member; the member loses access immediately.
    assert admin.delete(f"/api/v1/workspaces/{ws}/members/{member.id}").status_code == 204
    r = member.get(f"/api/v1/workspaces/{ws}")
    assert r.status_code == 404
    # Admin may leave on their own.
    assert admin.delete(f"/api/v1/workspaces/{ws}/members/{admin.id}").status_code == 204
    assert admin.get(f"/api/v1/workspaces/{ws}").status_code == 404


def test_database_enforces_single_owner(team: dict[str, User], clean_state: str) -> None:
    with psycopg.connect(clean_state) as conn, pytest.raises(psycopg.errors.UniqueViolation):
        conn.execute(
            "UPDATE workspace_members SET role = 'owner' WHERE workspace_id = %s AND user_id = %s",
            (team["owner"].personal_workspace_id, team["admin"].id),
        )


# ---------------------------------------------------------------- projects


def test_project_lifecycle(team: dict[str, User], clean_state: str) -> None:
    ws = _ws(team)
    member, admin = team["member"], team["admin"]
    pid = _project(member, ws, "  Desk   lamp ")
    r = member.get(f"/api/v1/projects/{pid}")
    assert (
        r.status_code == 200 and r.json()["name"] == "Desk lamp" and r.json()["status"] == "active"
    )

    r = member.patch(f"/api/v1/projects/{pid}", json={"name": "Lamp"})
    assert r.status_code == 200 and r.json()["name"] == "Lamp"
    r = member.patch(f"/api/v1/projects/{pid}", json={"status": "archived"})
    assert r.json()["status"] == "archived" and r.json()["archived_at"]
    listed = member.get(f"/api/v1/projects?workspace_id={ws}").json()["items"]
    assert pid not in [p["id"] for p in listed]
    listed = member.get(f"/api/v1/projects?workspace_id={ws}&include_archived=true").json()["items"]
    assert pid in [p["id"] for p in listed]
    r = member.patch(f"/api/v1/projects/{pid}", json={"status": "active"})
    assert r.json()["status"] == "active" and r.json()["archived_at"] is None

    assert member.patch(f"/api/v1/projects/{pid}", json={}).status_code == 422
    assert member.patch(f"/api/v1/projects/{pid}", json={"status": "deleted"}).status_code == 422

    # Members cannot delete; admins can. Deletion is immediate for every endpoint.
    r = member.delete(f"/api/v1/projects/{pid}")
    assert r.status_code == 403 and error_code(r) == "FORBIDDEN"
    r = admin.delete(f"/api/v1/projects/{pid}")
    assert r.status_code == 202 and r.json()["status"] == "deletion_scheduled"
    for call in (admin.get, admin.delete):
        assert call(f"/api/v1/projects/{pid}").status_code == 404
    assert admin.patch(f"/api/v1/projects/{pid}", json={"name": "x"}).status_code == 404

    with psycopg.connect(clean_state) as conn:
        actions = [
            r[0]
            for r in conn.execute(
                "SELECT action FROM audit_events WHERE target_id = %s ORDER BY created_at", (pid,)
            )
        ]
    assert actions == [
        "project.created",
        "project.renamed",
        "project.archived",
        "project.restored",
        "project.deletion_requested",
    ]


def test_project_pagination(team: dict[str, User]) -> None:
    ws = _ws(team)
    owner = team["owner"]
    created = [_project(owner, ws, f"P{i}") for i in range(5)]
    seen: list[str] = []
    cursor = None
    pages = 0
    while True:
        url = f"/api/v1/projects?workspace_id={ws}&limit=2" + (
            f"&cursor={cursor}" if cursor else ""
        )
        body = owner.get(url).json()
        seen += [p["id"] for p in body["items"]]
        pages += 1
        cursor = body["next_cursor"]
        if cursor is None:
            break
    assert pages == 3
    assert seen == list(reversed(created))  # newest first, no duplicates, none missing
    r = owner.get(f"/api/v1/projects?workspace_id={ws}&cursor=not-a-cursor")
    assert r.status_code == 422 and error_code(r) == "INVALID_CURSOR"
    assert owner.get(f"/api/v1/projects?workspace_id={ws}&limit=101").status_code == 422


def test_audit_log_is_append_only(team: dict[str, User], clean_state: str) -> None:
    with psycopg.connect(clean_state) as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("UPDATE audit_events SET action = 'tampered'")
        conn.rollback()
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("DELETE FROM audit_events")
