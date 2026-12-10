"""End-to-end smoke of the documented developer path against a running API.

register -> read the verification link from the development mail sink -> verify -> sign in
-> create a project in the personal workspace -> read it back -> cross-site write refused
-> signed image upload -> sandboxed preflight -> signed download of the original -> confirm.

Standard library only. Usage: python scripts/smoke_auth.py <api_base_url> <mail_dir>
"""

from __future__ import annotations

import json
import re
import sys
import time
import uuid
from http.cookiejar import CookieJar
from pathlib import Path
from typing import Any
from urllib.error import HTTPError
from urllib.request import HTTPCookieProcessor, Request, build_opener

TOKEN = re.compile(r"token=([A-Za-z0-9_-]{43})")


def check(condition: object, detail: object) -> None:
    """Like assert, but not removed by python -O."""
    if not condition:
        raise SystemExit(f"auth smoke FAILED: {detail}")


def main(base: str, mail_dir: Path) -> int:
    opener = build_opener(HTTPCookieProcessor(CookieJar()))

    def call(
        method: str, path: str, body: object = None, headers: dict[str, str] | None = None
    ) -> tuple[int, Any]:
        data = json.dumps(body).encode() if body is not None else None
        req = Request(  # noqa: S310 - base URL is the local smoke API given on the command line
            base + path,
            data=data,
            method=method,
            headers={"Content-Type": "application/json", **(headers or {})},
        )
        try:
            with opener.open(req, timeout=10) as resp:
                raw = resp.read()
                return resp.status, json.loads(raw) if raw else None
        except HTTPError as err:
            return err.code, json.loads(err.read() or b"null")

    email = f"smoke-{uuid.uuid4().hex[:8]}@example.test"
    password = "smoke test passphrase"  # noqa: S105 - throwaway account in a throwaway DB
    status, _ = call("POST", "/api/v1/auth/register", {"email": email, "password": password})
    check(status == 202, status)

    token = None
    for _ in range(20):
        for f in sorted(mail_dir.glob("verify_email-*.eml")):
            text = f.read_text()
            if email in text and (m := TOKEN.search(text)):
                token = m.group(1)
        if token:
            break
        time.sleep(0.25)
    check(token, "verification mail not found in the development mail sink")

    check(call("POST", "/api/v1/auth/verify-email", {"token": token})[0] == 200, "verify-email")
    status, me = call("POST", "/api/v1/auth/login", {"email": email, "password": password})
    check(status == 200 and me["email"] == email, (status, me))

    status, workspaces = call("GET", "/api/v1/workspaces")
    check(
        status == 200 and len(workspaces) == 1 and workspaces[0]["role"] == "owner",
        'status == 200 and len(workspaces) == 1 and workspaces[0]["role"] == "owner"',
    )
    ws = workspaces[0]["id"]
    status, project = call("POST", "/api/v1/projects", {"workspace_id": ws, "name": "Smoke"})
    check(status == 201, (status, project))
    status, again = call("GET", f"/api/v1/projects/{project['id']}")
    check(status == 200 and again["name"] == "Smoke", 'status == 200 and again["name"] == "Smoke"')

    status, body = call(
        "POST",
        "/api/v1/projects",
        {"workspace_id": ws, "name": "x"},
        {"Origin": "https://evil.example"},
    )
    check(status == 403 and body["error"]["code"] == "CSRF_ORIGIN_REJECTED", (status, body))

    # Phase 3: signed upload -> sandboxed preflight -> signed download -> confirm.
    image = (
        Path(__file__).resolve().parent.parent / "tests/fixtures/images/good_front.jpg"
    ).read_bytes()
    pid = project["id"]
    status, ticket = call(
        "POST",
        f"/api/v1/projects/{pid}/uploads",
        {"content_type": "image/jpeg", "size_bytes": len(image)},
    )
    check(status == 201 and ticket["upload_url"].startswith(base), (status, ticket))
    put = Request(  # noqa: S310 - signed URL issued by the local smoke API
        ticket["upload_url"], data=image, method="PUT", headers=ticket["headers"]
    )
    with build_opener().open(put, timeout=10) as resp:  # no cookies: the signature is enough
        check(resp.status == 204, resp.status)
    status, added = call(
        "POST",
        f"/api/v1/projects/{pid}/uploads/{ticket['upload_id']}/complete",
        {"view_role": "front"},
    )
    check(status == 201 and added["width"] == 1024, (status, added))
    with build_opener().open(added["links"]["original"], timeout=10) as resp:
        check(resp.read() == image, "original not preserved byte for byte")
    status, _ = call("POST", f"/api/v1/projects/{pid}/inputs/confirm", {"mode": "single"})
    check(status == 204, status)

    check(call("POST", "/api/v1/auth/logout")[0] == 204, "logout")
    check(call("GET", "/api/v1/auth/me")[0] == 401, "session still valid after logout")
    print(
        "auth smoke ok: register, email link, login, project create/read, CSRF refusal,"
        " signed upload + preflight + download + confirm, logout"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], Path(sys.argv[2])))
