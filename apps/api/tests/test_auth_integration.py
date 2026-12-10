"""Authentication flows against real PostgreSQL and Redis (FR-001, SEC-05, FR-018)."""

from __future__ import annotations

from datetime import timedelta

import psycopg
import pytest
from fastapi import FastAPI

from .apiclient import (
    PASSWORD,
    MemoryMailer,
    error_code,
    login,
    make_user,
    new_client,
    register_and_verify,
    without_request_id,
)

pytestmark = pytest.mark.integration

EMAIL = "alice@example.test"


def _audit_actions(db_url: str) -> list[str]:
    with psycopg.connect(db_url) as conn:
        return [r[0] for r in conn.execute("SELECT action FROM audit_events ORDER BY created_at")]


def test_register_verify_login_me_logout(
    app: FastAPI, mailer: MemoryMailer, clean_state: str
) -> None:
    c = new_client(app)
    r = c.post(
        "/api/v1/auth/register", json={"email": "  Alice@Example.TEST ", "password": PASSWORD}
    )
    assert r.status_code == 202

    # Cannot sign in before verifying (only revealed after the correct password).
    r = c.post("/api/v1/auth/login", json={"email": EMAIL, "password": PASSWORD})
    assert r.status_code == 403 and error_code(r) == "EMAIL_NOT_VERIFIED"

    token = mailer.token(EMAIL, "verify_email")
    assert c.post("/api/v1/auth/verify-email", json={"token": token}).status_code == 200
    # Single use.
    r = c.post("/api/v1/auth/verify-email", json={"token": token})
    assert r.status_code == 400 and error_code(r) == "INVALID_TOKEN"

    r = c.post("/api/v1/auth/login", json={"email": EMAIL, "password": PASSWORD})
    assert r.status_code == 200
    assert r.json()["email"] == EMAIL and r.json()["email_verified"] is True
    cookie = r.headers["set-cookie"].lower()
    assert "i2m_session=" in cookie and "httponly" in cookie and "samesite=lax" in cookie

    assert c.get("/api/v1/auth/me").json()["email"] == EMAIL
    workspaces = c.get("/api/v1/workspaces").json()
    assert [(w["name"], w["role"]) for w in workspaces] == [("Personal", "owner")]

    assert c.post("/api/v1/auth/logout").status_code == 204
    r = c.get("/api/v1/auth/me")
    assert r.status_code == 401 and error_code(r) == "UNAUTHENTICATED"

    actions = _audit_actions(clean_state)
    for expected in (
        "user.registered",
        "workspace.created",
        "user.email_verified",
        "auth.login_succeeded",
        "auth.logout",
    ):
        assert expected in actions


def test_stolen_cookie_stops_working_after_logout(app: FastAPI, mailer: MemoryMailer) -> None:
    user = make_user(app, mailer)
    stolen = user.client.cookies.get("i2m_session")
    assert stolen
    attacker = new_client(app)
    attacker.cookies.set("i2m_session", stolen)
    assert attacker.get("/api/v1/auth/me").status_code == 200
    user.post("/api/v1/auth/logout")
    assert attacker.get("/api/v1/auth/me").status_code == 401


def test_registration_does_not_reveal_existing_accounts(
    app: FastAPI, mailer: MemoryMailer, clean_state: str
) -> None:
    register_and_verify(app, mailer, EMAIL)
    c = new_client(app)
    fresh = c.post(
        "/api/v1/auth/register", json={"email": "new@example.test", "password": PASSWORD}
    )
    again = c.post("/api/v1/auth/register", json={"email": EMAIL, "password": PASSWORD})
    assert fresh.status_code == again.status_code == 202
    assert fresh.json() == again.json()
    # The real owner is told by email; no second account or workspace exists.
    assert mailer.last(EMAIL, "account_exists")
    with psycopg.connect(clean_state) as conn:
        row = conn.execute("SELECT count(*) FROM users WHERE email = %s", (EMAIL,)).fetchone()
    assert row is not None and row[0] == 1


def test_login_failures_are_indistinguishable(app: FastAPI, mailer: MemoryMailer) -> None:
    register_and_verify(app, mailer, EMAIL)
    c = new_client(app)
    wrong_pw = c.post("/api/v1/auth/login", json={"email": EMAIL, "password": "wrong password!!"})
    no_user = c.post(
        "/api/v1/auth/login", json={"email": "nobody@example.test", "password": "wrong password!!"}
    )
    assert wrong_pw.status_code == no_user.status_code == 401
    assert without_request_id(wrong_pw) == without_request_id(no_user)
    assert error_code(wrong_pw) == "INVALID_CREDENTIALS"


def test_passwords_and_tokens_never_stored_in_clear(
    app: FastAPI, mailer: MemoryMailer, clean_state: str
) -> None:
    user = make_user(app, mailer, EMAIL)
    cookie = user.client.cookies.get("i2m_session")
    assert cookie
    with psycopg.connect(clean_state) as conn:
        dump = conn.execute(
            "SELECT string_agg(t::text, ' ') FROM ("
            " SELECT row_to_json(u)::text AS t FROM users u"
            " UNION ALL SELECT row_to_json(s)::text FROM auth_sessions s"
            " UNION ALL SELECT row_to_json(e)::text FROM email_tokens e"
            " UNION ALL SELECT row_to_json(a)::text FROM audit_events a) x"
        ).fetchone()
        pw_hash = conn.execute("SELECT password_hash FROM users").fetchone()
    assert dump is not None and pw_hash is not None
    assert PASSWORD not in dump[0]
    assert cookie not in dump[0]
    assert pw_hash[0].startswith("$argon2id$")


def test_expired_verification_link_is_rejected(
    app: FastAPI, mailer: MemoryMailer, clean_state: str
) -> None:
    c = new_client(app)
    c.post("/api/v1/auth/register", json={"email": EMAIL, "password": PASSWORD})
    token = mailer.token(EMAIL, "verify_email")
    with psycopg.connect(clean_state) as conn:
        conn.execute("UPDATE email_tokens SET expires_at = now() - interval '1 second'")
    r = c.post("/api/v1/auth/verify-email", json={"token": token})
    assert r.status_code == 400 and error_code(r) == "INVALID_TOKEN"


def test_resend_verification_supersedes_old_link(app: FastAPI, mailer: MemoryMailer) -> None:
    c = new_client(app)
    c.post("/api/v1/auth/register", json={"email": EMAIL, "password": PASSWORD})
    first = mailer.token(EMAIL, "verify_email")
    r = c.post("/api/v1/auth/verify-email/resend", json={"email": EMAIL})
    unknown = c.post("/api/v1/auth/verify-email/resend", json={"email": "nobody@example.test"})
    assert r.status_code == unknown.status_code == 202 and r.json() == unknown.json()
    second = mailer.token(EMAIL, "verify_email")
    assert first != second
    assert c.post("/api/v1/auth/verify-email", json={"token": first}).status_code == 400
    assert c.post("/api/v1/auth/verify-email", json={"token": second}).status_code == 200


def test_password_reset_flow_revokes_all_sessions(
    app: FastAPI, mailer: MemoryMailer, clean_state: str
) -> None:
    user = make_user(app, mailer, EMAIL)
    other_device = login(app, EMAIL)
    c = new_client(app)
    known = c.post("/api/v1/auth/password-reset/request", json={"email": EMAIL})
    unknown = c.post("/api/v1/auth/password-reset/request", json={"email": "nobody@example.test"})
    assert known.status_code == unknown.status_code == 202 and known.json() == unknown.json()
    assert not [m for m in mailer.sent if m.to == "nobody@example.test"]

    token = mailer.token(EMAIL, "reset_password")
    new_password = "a completely new passphrase"
    r = c.post(
        "/api/v1/auth/password-reset/confirm", json={"token": token, "new_password": new_password}
    )
    assert r.status_code == 200
    # Token is single use; every existing session is gone.
    r = c.post(
        "/api/v1/auth/password-reset/confirm", json={"token": token, "new_password": new_password}
    )
    assert r.status_code == 400
    assert user.get("/api/v1/auth/me").status_code == 401
    assert other_device.get("/api/v1/auth/me").status_code == 401
    # Old password fails, new one works.
    assert (
        c.post("/api/v1/auth/login", json={"email": EMAIL, "password": PASSWORD}).status_code == 401
    )
    login(app, EMAIL, new_password)
    assert "auth.password_reset_completed" in _audit_actions(clean_state)


def test_password_reset_link_expires(app: FastAPI, mailer: MemoryMailer, clean_state: str) -> None:
    register_and_verify(app, mailer, EMAIL)
    c = new_client(app)
    c.post("/api/v1/auth/password-reset/request", json={"email": EMAIL})
    token = mailer.token(EMAIL, "reset_password")
    with psycopg.connect(clean_state) as conn:
        conn.execute(
            "UPDATE email_tokens SET expires_at = now() - %s WHERE purpose = 'reset_password'",
            (timedelta(seconds=1),),
        )
    r = c.post(
        "/api/v1/auth/password-reset/confirm",
        json={"token": token, "new_password": "a completely new passphrase"},
    )
    assert r.status_code == 400 and error_code(r) == "INVALID_TOKEN"


def test_change_password_keeps_current_session_only(app: FastAPI, mailer: MemoryMailer) -> None:
    user = make_user(app, mailer, EMAIL)
    other = login(app, EMAIL)
    r = user.post(
        "/api/v1/auth/password/change",
        json={"current_password": "wrong password!!", "new_password": "another long passphrase"},
    )
    assert r.status_code == 400 and error_code(r) == "INVALID_CURRENT_PASSWORD"
    r = user.post(
        "/api/v1/auth/password/change",
        json={"current_password": PASSWORD, "new_password": "another long passphrase"},
    )
    assert r.status_code == 200
    assert user.get("/api/v1/auth/me").status_code == 200
    assert other.get("/api/v1/auth/me").status_code == 401


def test_sessions_list_and_revoke(app: FastAPI, mailer: MemoryMailer) -> None:
    alice = make_user(app, mailer, EMAIL)
    laptop = login(app, EMAIL)
    sessions = alice.get("/api/v1/auth/sessions").json()
    assert len(sessions) == 2
    assert sum(s["current"] for s in sessions) == 1
    other_id = next(s["id"] for s in sessions if not s["current"])

    bob = make_user(app, mailer)
    # Bob cannot revoke (or learn about) Alice's session: same answer as a random id.
    r = bob.delete(f"/api/v1/auth/sessions/{other_id}")
    assert r.status_code == 404 and error_code(r) == "NOT_FOUND"
    assert laptop.get("/api/v1/auth/me").status_code == 200

    assert alice.delete(f"/api/v1/auth/sessions/{other_id}").status_code == 204
    assert laptop.get("/api/v1/auth/me").status_code == 401
    assert len(alice.get("/api/v1/auth/sessions").json()) == 1


def test_expired_session_is_rejected(app: FastAPI, mailer: MemoryMailer, clean_state: str) -> None:
    user = make_user(app, mailer)
    with psycopg.connect(clean_state) as conn:
        conn.execute("UPDATE auth_sessions SET expires_at = now() - interval '1 second'")
    assert user.get("/api/v1/auth/me").status_code == 401


def test_disabled_user_is_locked_out(app: FastAPI, mailer: MemoryMailer, clean_state: str) -> None:
    user = make_user(app, mailer, EMAIL)
    with psycopg.connect(clean_state) as conn:
        conn.execute("UPDATE users SET status = 'disabled'")
    assert user.get("/api/v1/auth/me").status_code == 401
    r = new_client(app).post("/api/v1/auth/login", json={"email": EMAIL, "password": PASSWORD})
    assert r.status_code == 401 and error_code(r) == "INVALID_CREDENTIALS"


def test_login_is_rate_limited_per_email(
    app: FastAPI, mailer: MemoryMailer, clean_state: str
) -> None:
    register_and_verify(app, mailer, EMAIL)
    c = new_client(app)
    for _ in range(5):
        r = c.post("/api/v1/auth/login", json={"email": EMAIL, "password": "wrong password!!"})
        assert r.status_code == 401
    r = c.post("/api/v1/auth/login", json={"email": EMAIL, "password": PASSWORD})
    assert r.status_code == 429 and error_code(r) == "RATE_LIMITED"
    assert int(r.headers["Retry-After"]) > 0
    assert _audit_actions(clean_state).count("auth.login_failed") == 5


def test_cross_site_post_is_refused(app: FastAPI, mailer: MemoryMailer) -> None:
    user = make_user(app, mailer)
    r = user.post(
        "/api/v1/workspaces", json={"name": "x"}, headers={"Origin": "https://evil.example"}
    )
    assert r.status_code == 403 and error_code(r) == "CSRF_ORIGIN_REJECTED"
    r = user.post(
        "/api/v1/workspaces", json={"name": "x"}, headers={"Sec-Fetch-Site": "cross-site"}
    )
    assert r.status_code == 403
    r = user.post(
        "/api/v1/workspaces", json={"name": "x"}, headers={"Origin": "http://localhost:3000"}
    )
    assert r.status_code == 201


def test_tampered_or_garbage_cookie_is_unauthenticated(app: FastAPI) -> None:
    for value in ("garbage", "x" * 43, "' OR 1=1 --"):
        c = new_client(app)
        c.cookies.set("i2m_session", value)
        assert c.get("/api/v1/auth/me").status_code == 401
