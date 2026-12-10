"""Helpers for integration tests: a mail sink, a per-user HTTP client and user factories."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx2 import Response

from image2mesh_api.mail import MailMessage

PASSWORD = "correct horse battery staple"
_TOKEN = re.compile(r"token=([A-Za-z0-9_-]{43})")


@dataclass
class MemoryMailer:
    sent: list[MailMessage] = field(default_factory=list)

    def send(self, message: MailMessage) -> None:
        self.sent.append(message)

    def last(self, to: str, template: str) -> MailMessage:
        for message in reversed(self.sent):
            if message.to == to and message.template == template:
                return message
        raise AssertionError(f"no {template!r} mail to {to}")

    def token(self, to: str, template: str) -> str:
        match = _TOKEN.search(self.last(to, template).body)
        assert match, "mail has no token link"
        return match.group(1)


@dataclass
class User:
    """One signed-in browser: its own cookie jar."""

    email: str
    client: TestClient
    id: uuid.UUID
    personal_workspace_id: uuid.UUID

    def get(self, url: str, **kw: Any) -> Response:
        return self.client.get(url, **kw)

    def post(self, url: str, **kw: Any) -> Response:
        return self.client.post(url, **kw)

    def patch(self, url: str, **kw: Any) -> Response:
        return self.client.patch(url, **kw)

    def delete(self, url: str, **kw: Any) -> Response:
        return self.client.delete(url, **kw)


def new_client(app: FastAPI) -> TestClient:
    return TestClient(app, raise_server_exceptions=False)


def register_and_verify(app: FastAPI, mailer: MemoryMailer, email: str) -> None:
    client = new_client(app)
    r = client.post("/api/v1/auth/register", json={"email": email, "password": PASSWORD})
    assert r.status_code == 202, r.text
    token = mailer.token(email, "verify_email")
    r = client.post("/api/v1/auth/verify-email", json={"token": token})
    assert r.status_code == 200, r.text


def login(app: FastAPI, email: str, password: str = PASSWORD) -> TestClient:
    client = new_client(app)
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return client


def make_user(app: FastAPI, mailer: MemoryMailer, email: str | None = None) -> User:
    email = email or f"user-{uuid.uuid4().hex[:10]}@example.test"
    register_and_verify(app, mailer, email)
    client = login(app, email)
    me = client.get("/api/v1/auth/me").json()
    workspaces = client.get("/api/v1/workspaces").json()
    assert len(workspaces) == 1 and workspaces[0]["role"] == "owner"
    return User(email, client, uuid.UUID(me["id"]), uuid.UUID(workspaces[0]["id"]))


def add_member(app: FastAPI, mailer: MemoryMailer, owner: User, member: User, role: str) -> None:
    """Invite ``member`` into ``owner``'s personal workspace and accept."""
    r = owner.post(
        f"/api/v1/workspaces/{owner.personal_workspace_id}/invitations",
        json={"email": member.email, "role": role},
    )
    assert r.status_code == 201, r.text
    token = mailer.token(member.email, "workspace_invitation")
    r = member.post("/api/v1/invitations/accept", json={"token": token})
    assert r.status_code == 200, r.text
    assert r.json()["role"] == role


def error_code(r: Response) -> str:
    body = r.json()
    assert isinstance(body, dict), body
    code = body["error"]["code"]
    assert isinstance(code, str)
    return code


def without_request_id(r: Response) -> dict[str, Any]:
    body = r.json()
    assert isinstance(body, dict)
    body["error"].pop("request_id", None)
    return body
