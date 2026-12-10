"""Unit tests for security building blocks. No database or Redis needed."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from image2mesh_api import pagination, tokens
from image2mesh_api.csrf import origin_allowed
from image2mesh_api.errors import AppError
from image2mesh_api.mail import FileMailSink, MailerNotConfiguredError, MailMessage, build_mailer
from image2mesh_api.main import create_app
from image2mesh_api.modules.identity import passwords
from image2mesh_api.modules.identity.schemas import RegisterRequest, normalize_email
from image2mesh_api.modules.workspaces.roles import (
    PERMISSIONS,
    Action,
    Role,
    allowed,
    can_change_role,
    can_invite_as,
    can_remove,
)

from .conftest import FakeProbes, make_settings

# ---------------------------------------------------------------- passwords and tokens


def test_password_hash_is_argon2id_and_verifies() -> None:
    h = passwords.hash_password("a long enough password")
    assert h.startswith("$argon2id$")
    assert "a long enough password" not in h
    assert passwords.verify_password(h, "a long enough password")
    assert not passwords.verify_password(h, "a long enough passwore")
    assert not passwords.verify_password("not-a-hash", "x")
    assert not passwords.needs_rehash(h)


def test_tokens_are_random_and_stored_as_digest() -> None:
    a, a_hash = tokens.new_token()
    b, _ = tokens.new_token()
    assert a != b
    assert tokens.well_formed(a)
    assert len(a_hash) == 32 and a_hash == tokens.digest(a)
    assert a.encode() not in a_hash


@pytest.mark.parametrize("bad", ["", "short", "x" * 44, "a" * 42 + "!", "é" * 43])
def test_malformed_tokens_are_rejected_before_lookup(bad: str) -> None:
    assert not tokens.well_formed(bad)


# ---------------------------------------------------------------- input validation


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("  Alice@Example.COM ", "alice@example.com"),
        ("a.b+c@sub.example.org", "a.b+c@sub.example.org"),
    ],
)
def test_email_normalisation(raw: str, expected: str) -> None:
    assert normalize_email(raw) == expected


@pytest.mark.parametrize(
    "bad", ["", "no-at", "a@b", "a b@example.com", "a@@example.com", "x" * 250 + "@ex.com"]
)
def test_invalid_emails(bad: str) -> None:
    with pytest.raises(ValueError, match="valid email"):
        normalize_email(bad)


def test_password_length_policy() -> None:
    with pytest.raises(ValueError, match="at least 12"):
        RegisterRequest(email="a@example.com", password="short")
    with pytest.raises(ValueError, match="at most 128"):
        RegisterRequest(email="a@example.com", password="x" * 129)
    assert RegisterRequest(email="A@Example.com", password="x" * 12).email == "a@example.com"


# ---------------------------------------------------------------- permission matrix


def test_every_action_has_a_permission_entry() -> None:
    assert set(PERMISSIONS) == set(Action)


@pytest.mark.parametrize(
    ("role", "action", "expected"),
    [
        (Role.MEMBER, Action.VIEW_WORKSPACE, True),
        (Role.MEMBER, Action.CREATE_PROJECT, True),
        (Role.MEMBER, Action.EDIT_PROJECT, True),
        (Role.MEMBER, Action.DELETE_PROJECT, False),
        (Role.MEMBER, Action.MANAGE_INVITATIONS, False),
        (Role.MEMBER, Action.RENAME_WORKSPACE, False),
        (Role.MEMBER, Action.CHANGE_ROLES, False),
        (Role.ADMIN, Action.DELETE_PROJECT, True),
        (Role.ADMIN, Action.MANAGE_INVITATIONS, True),
        (Role.ADMIN, Action.CHANGE_ROLES, False),
        (Role.OWNER, Action.CHANGE_ROLES, True),
    ],
)
def test_permission_matrix(role: Role, action: Action, expected: bool) -> None:
    assert allowed(role, action) is expected


def test_member_management_rules() -> None:
    assert can_invite_as(Role.OWNER, Role.ADMIN)
    assert can_invite_as(Role.ADMIN, Role.MEMBER)
    assert not can_invite_as(Role.ADMIN, Role.ADMIN)
    assert not can_invite_as(Role.OWNER, Role.OWNER)
    assert not can_invite_as(Role.MEMBER, Role.MEMBER)
    assert can_change_role(Role.OWNER, Role.MEMBER, Role.ADMIN)
    assert not can_change_role(Role.OWNER, Role.OWNER, Role.ADMIN)
    assert not can_change_role(Role.ADMIN, Role.MEMBER, Role.ADMIN)
    assert can_remove(Role.ADMIN, Role.MEMBER, is_self=False)
    assert not can_remove(Role.ADMIN, Role.ADMIN, is_self=False)
    assert can_remove(Role.MEMBER, Role.MEMBER, is_self=True)
    assert not can_remove(Role.OWNER, Role.OWNER, is_self=True)
    assert not can_remove(Role.MEMBER, Role.ADMIN, is_self=False)


# ---------------------------------------------------------------- CSRF origin guard


ALLOWED = {"http://localhost:3000"}


@pytest.mark.parametrize(
    ("method", "origin", "site", "ok"),
    [
        ("GET", "https://evil.example", "cross-site", True),  # safe methods never blocked
        ("POST", "http://localhost:3000", "same-site", True),
        ("POST", "http://localhost:3000/", None, True),
        ("POST", "https://evil.example", None, False),
        ("DELETE", "null", None, False),
        ("PATCH", None, "cross-site", False),
        ("POST", None, None, True),  # non-browser client: cannot carry a victim's cookie
        ("POST", None, "same-origin", True),
    ],
)
def test_origin_guard(method: str, origin: str | None, site: str | None, ok: bool) -> None:
    assert origin_allowed(method, origin, site, ALLOWED) is ok


def test_origin_guard_returns_error_envelope(client: TestClient) -> None:
    r = client.post(
        "/api/v1/auth/login",
        json={"email": "a@example.com", "password": "x"},
        headers={"Origin": "https://evil.example"},
    )
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "CSRF_ORIGIN_REJECTED"
    assert r.json()["error"]["request_id"] == r.headers["X-Request-ID"]


# ---------------------------------------------------------------- pagination cursors


def test_cursor_round_trip() -> None:
    c = pagination.Cursor(datetime(2026, 1, 2, 3, 4, 5, 6, tzinfo=timezone.utc), uuid.uuid4())
    assert pagination.decode(pagination.encode(c)) == c


@pytest.mark.parametrize("bad", ["", "%%%", "bm90IGpzb24", "WyIyMDI2LTAxLTAxIiwiYSJd"])
def test_bad_cursor_is_a_client_error(bad: str) -> None:
    with pytest.raises(AppError) as exc:
        pagination.decode(bad)
    assert exc.value.code == "INVALID_CURSOR"


# ---------------------------------------------------------------- startup guards


def test_dev_mail_sink_refused_in_production() -> None:
    with pytest.raises(MailerNotConfiguredError):
        build_mailer(make_settings(app_env="production"))
    with pytest.raises(MailerNotConfiguredError):
        create_app(make_settings(app_env="production"), FakeProbes())


def test_session_cookie_secure_in_production_only() -> None:
    assert make_settings(app_env="production").session_cookie_secure
    assert not make_settings(app_env="development").session_cookie_secure


def test_protected_endpoint_requires_session_without_touching_db(client: TestClient) -> None:
    # No cookie: rejected before any database access, so this works with no database at all.
    r = client.get("/api/v1/workspaces")
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "UNAUTHENTICATED"


def test_dev_mail_sink_keeps_links_intact(tmp_path: Path) -> None:
    token = "A" * 43
    link = f"http://localhost:3000/verify-email?token={token}"
    FileMailSink(tmp_path).send(
        MailMessage("a@example.com", "Subject", f"Open:\n\n{link}\n", "verify_email")
    )
    files = list(tmp_path.glob("verify_email-*.eml"))
    assert len(files) == 1
    assert link in files[0].read_text()


def test_dev_signing_key_refused_in_production() -> None:
    from image2mesh_api.config import DEV_STORAGE_SIGNING_KEY  # noqa: PLC0415

    with pytest.raises(ValueError, match="STORAGE_SIGNING_KEY"):
        make_settings(app_env="production", storage_signing_key=SecretStr(DEV_STORAGE_SIGNING_KEY))
    with pytest.raises(ValueError, match="at least 32"):
        make_settings(storage_signing_key=SecretStr("short"))
