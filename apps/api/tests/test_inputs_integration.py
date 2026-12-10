"""Phase 3: secure upload, preflight, view roles, confirmation, storage cleanup.

Covers the PB Phase 3 verification list: good, low-resolution, blurry, dark, rotated, corrupt,
oversized, duplicate and mixed-view inputs; upload authorization, signed URL expiry, file
cleanup; and that only advisory warnings can be overridden.
"""

from __future__ import annotations

import hashlib
import io
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import psycopg
import pytest
from fastapi import FastAPI
from PIL import Image

from image2mesh_api.config import DEV_STORAGE_SIGNING_KEY
from image2mesh_api.storage import Signer

from .apiclient import (
    FIXTURE_IMAGES,
    MemoryMailer,
    User,
    add_member,
    error_code,
    make_user,
    new_client,
    new_project,
    start_upload,
    upload_image,
)

pytestmark = pytest.mark.integration


@pytest.fixture
def owner(app: FastAPI, mailer: MemoryMailer) -> User:
    return make_user(app, mailer)


def _storage(app: FastAPI) -> Path:
    path: Path = app.state.settings.storage_dir
    return path


def _stored_files(app: FastAPI) -> list[Path]:
    root = _storage(app)
    return (
        sorted(p for p in (root / "ws").rglob("*") if p.is_file()) if (root / "ws").exists() else []
    )


def _inputs(user: User, pid: str) -> dict[str, Any]:
    r = user.get(f"/api/v1/projects/{pid}/inputs")
    assert r.status_code == 200, r.text
    body: dict[str, Any] = r.json()
    return body


def _codes(summary: dict[str, Any]) -> set[str]:
    return {i["code"] for i in summary["issues"]}


def _keys(summary: dict[str, Any], severity: str) -> list[str]:
    return [i["key"] for i in summary["issues"] if i["severity"] == severity]


def _confirm(user: User, pid: str, mode: str, acks: list[str] | None = None) -> Any:
    return user.post(
        f"/api/v1/projects/{pid}/inputs/confirm",
        json={"mode": mode, "acknowledged_warnings": acks or []},
    )


# --------------------------------------------------------------------------- happy path


def test_single_good_image_flow(app: FastAPI, owner: User, clean_state: str) -> None:
    pid = new_project(owner)
    r = upload_image(owner, pid, "good_front.jpg", "front")
    assert r.status_code == 201, r.text
    image = r.json()
    assert (image["width"], image["height"]) == (1024, 768)
    assert image["subject"]["category"] == "UNKNOWN" and image["subject"]["confidence"] is None
    assert "/api/v1/assets/" in image["links"]["thumbnail"]
    assert "ws/" not in str(image)  # storage keys never leave the server

    summary = _inputs(owner, pid)
    assert summary["status"] == "draft" and summary["mode"] == "single"
    assert summary["can_confirm"] is True
    assert summary["enhancement"] == "not_available"
    assert _keys(summary, "blocking") == [] and _keys(summary, "advisory") == []

    assert _confirm(owner, pid, "single").status_code == 204
    summary = _inputs(owner, pid)
    assert summary["status"] == "confirmed" and summary["confirmed_at"]

    # Original preserved byte for byte; derived copies carry no EXIF.
    client = new_client(app)
    original = client.get(image["links"]["original"])
    assert original.status_code == 200
    assert original.content == (FIXTURE_IMAGES / "good_front.jpg").read_bytes()
    assert original.headers["x-content-type-options"] == "nosniff"
    assert original.headers["content-disposition"].startswith("attachment")
    thumb = client.get(image["links"]["thumbnail"])
    assert thumb.headers["content-type"] == "image/webp"
    with Image.open(io.BytesIO(thumb.content)) as t:
        assert max(t.size) == 512

    with psycopg.connect(clean_state) as conn:
        actions = [
            r[0] for r in conn.execute("SELECT action FROM audit_events ORDER BY created_at")
        ]
    assert "input_image.added" in actions and "inputs.confirmed" in actions


def test_rotated_photo_is_normalized(app: FastAPI, owner: User) -> None:
    pid = new_project(owner)
    image = upload_image(owner, pid, "rotated_exif.jpg").json()
    assert (image["width"], image["height"]) == (1024, 768)
    assert image["metrics"]["exif_orientation"] == 6
    assert "ORIENTATION_CORRECTED" in _codes(_inputs(owner, pid))
    normalized = new_client(app).get(image["links"]["normalized"])
    with Image.open(io.BytesIO(normalized.content)) as n:
        assert n.size == (1024, 768) and not n.getexif()


# --------------------------------------------------------------------------- QA and overrides


@pytest.mark.parametrize(
    ("fixture", "code"),
    [
        ("low_res.jpg", "LOW_RESOLUTION"),
        ("blurry.jpg", "IMAGE_BLURRY"),
        ("dark.jpg", "UNDEREXPOSED"),
        ("busy_background.jpg", "BACKGROUND_COMPLEX"),
    ],
)
def test_advisory_warning_must_be_acknowledged(owner: User, fixture: str, code: str) -> None:
    pid = new_project(owner)
    assert upload_image(owner, pid, fixture).status_code == 201
    summary = _inputs(owner, pid)
    advisory = [i for i in summary["issues"] if i["code"] == code]
    assert advisory and advisory[0]["overridable"] is True and advisory[0]["action"]
    assert summary["can_confirm"] is True  # advisories never block confirmation outright

    r = _confirm(owner, pid, "single")
    assert r.status_code == 409 and error_code(r) == "WARNINGS_NOT_ACKNOWLEDGED"
    assert _confirm(owner, pid, "single", _keys(summary, "advisory")).status_code == 204
    assert sorted(_inputs(owner, pid)["acknowledged_warnings"]) == sorted(
        _keys(summary, "advisory")
    )


def test_blocking_issue_cannot_be_overridden(owner: User) -> None:
    pid = new_project(owner)
    assert upload_image(owner, pid, "blank.png").status_code == 201
    summary = _inputs(owner, pid)
    blocking = _keys(summary, "blocking")
    assert summary["can_confirm"] is False and len(blocking) == 1 and "IMAGE_BLANK" in blocking[0]

    r = _confirm(owner, pid, "single", blocking)
    assert r.status_code == 422 and error_code(r) == "BLOCKING_ISSUE_NOT_OVERRIDABLE"
    r = _confirm(owner, pid, "single")
    assert r.status_code == 409 and error_code(r) == "INPUTS_BLOCKED"
    r = _confirm(owner, pid, "single", ["set:MADE_UP"])
    assert r.status_code == 422 and error_code(r) == "UNKNOWN_ACKNOWLEDGEMENT"


@pytest.mark.parametrize(
    ("fixture", "code"),
    [
        ("corrupt_truncated.jpg", "CORRUPT_IMAGE"),
        ("not_an_image.jpg", "UNSUPPORTED_FORMAT"),
        ("fake_heic.heic", "UNSUPPORTED_FORMAT"),
        ("bomb.png", "IMAGE_TOO_MANY_PIXELS"),
        ("tiny.png", "IMAGE_TOO_SMALL"),
        ("animated.webp", "ANIMATED_IMAGE_UNSUPPORTED"),
    ],
)
def test_invalid_files_are_rejected_and_deleted(
    app: FastAPI, owner: User, clean_state: str, fixture: str, code: str
) -> None:
    pid = new_project(owner)
    r = upload_image(owner, pid, fixture)
    assert r.status_code == 422 and error_code(r) == code, r.text
    assert _stored_files(app) == []  # quarantined bytes removed, nothing derived kept
    assert _inputs(owner, pid)["images"] == []
    with psycopg.connect(clean_state) as conn:
        row = conn.execute("SELECT status, rejection_code FROM uploads").fetchone()
        audit = conn.execute(
            "SELECT details->>'code' FROM audit_events WHERE action = 'input_image.rejected'"
        ).fetchone()
    assert row == ("rejected", code) and audit == (code,)


def test_exact_duplicate_is_refused(app: FastAPI, owner: User) -> None:
    pid = new_project(owner)
    assert upload_image(owner, pid, "good_front.jpg", "front").status_code == 201
    r = upload_image(owner, pid, "good_front.jpg", "back")
    assert r.status_code == 409 and error_code(r) == "DUPLICATE_IMAGE"
    assert len(_inputs(owner, pid)["images"]) == 1
    assert len(_stored_files(app)) == 3  # original + normalized + thumbnail of the first only


# --------------------------------------------------------------------------- multi-view


def test_multi_view_roles_and_cross_view_checks(owner: User) -> None:
    pid = new_project(owner)
    front = upload_image(owner, pid, "good_front.jpg", "front").json()
    upload_image(owner, pid, "good_back.jpg", "back")
    summary = _inputs(owner, pid)
    assert summary["mode"] == "multi" and summary["can_confirm"] is True
    assert _keys(summary, "advisory") == []
    assert _confirm(owner, pid, "multi").status_code == 204

    # Same role twice is refused (IN-03).
    r = upload_image(owner, pid, "good_left.jpg", "front")
    assert r.status_code == 409 and error_code(r) == "VIEW_ROLE_TAKEN"

    # An unlabelled view blocks multi-view confirmation; upload order is never used.
    other = upload_image(owner, pid, "other_object.jpg").json()
    summary = _inputs(owner, pid)
    assert summary["status"] == "draft"  # adding an image resets confirmation
    assert f"{other['id']}:VIEW_ROLE_MISSING" in _keys(summary, "blocking")
    assert "VIEWS_MAY_SHOW_DIFFERENT_OBJECTS" in _codes(summary)
    r = owner.patch(f"/api/v1/projects/{pid}/inputs/{other['id']}", json={"view_role": "back"})
    assert r.status_code == 409 and error_code(r) == "VIEW_ROLE_TAKEN"
    r = owner.patch(f"/api/v1/projects/{pid}/inputs/{other['id']}", json={"view_role": "left"})
    assert r.status_code == 204
    summary = _inputs(owner, pid)
    assert summary["can_confirm"] is True
    assert _confirm(owner, pid, "single").status_code == 409  # 3 images in single mode
    assert _confirm(owner, pid, "multi", _keys(summary, "advisory")).status_code == 204

    # Mirrored copy of the front view.
    r = upload_image(owner, pid, "mirrored_front.jpg", "right")
    assert r.status_code == 201
    assert "POSSIBLY_MIRRORED" in _codes(_inputs(owner, pid))

    # D-04: at most four images.
    r = start_upload(owner, pid, b"x" * 100, "image/jpeg")
    assert r.status_code == 409 and error_code(r) == "INPUT_LIMIT_REACHED"
    assert front["id"] in {i["id"] for i in _inputs(owner, pid)["images"]}


def test_single_mode_rules(owner: User) -> None:
    pid = new_project(owner)
    r = _confirm(owner, pid, "single")
    assert r.status_code == 409 and error_code(r) == "INPUTS_BLOCKED"
    upload_image(owner, pid, "good_front.jpg")
    r = _confirm(owner, pid, "multi")
    assert r.status_code == 409 and error_code(r) == "INPUTS_BLOCKED"
    assert _confirm(owner, pid, "single").status_code == 204


# --------------------------------------------------------------------------- signed URLs


def _query(url: str) -> dict[str, str]:
    return {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}


def test_signed_upload_url_rules(app: FastAPI, owner: User) -> None:
    pid = new_project(owner)
    data = (FIXTURE_IMAGES / "good_front.jpg").read_bytes()
    ticket = start_upload(owner, pid, data, "image/jpeg").json()
    url, anonymous = ticket["upload_url"], new_client(app)
    base = url.split("?")[0]
    q = _query(url)

    # Tampered signature, wrong resource, wrong purpose, expired.
    r = anonymous.put(f"{base}?expires={q['expires']}&signature={'0' * 64}", content=data)
    assert r.status_code == 403 and error_code(r) == "SIGNED_URL_INVALID"
    signer = Signer(DEV_STORAGE_SIGNING_KEY.encode())
    exp, sig = signer.sign("download", ticket["upload_id"], 60)
    r = anonymous.put(f"{base}?expires={exp}&signature={sig}", content=data)
    assert r.status_code == 403 and error_code(r) == "SIGNED_URL_INVALID"
    exp, sig = signer.sign("upload", ticket["upload_id"], -5)
    r = anonymous.put(f"{base}?expires={exp}&signature={sig}", content=data)
    assert r.status_code == 403 and error_code(r) == "SIGNED_URL_EXPIRED"

    # Size must match the declaration; then the link works exactly once, without a session.
    r = anonymous.put(url, content=data[:-10])
    assert r.status_code == 400 and error_code(r) == "UPLOAD_SIZE_MISMATCH"
    assert anonymous.put(url, content=data).status_code == 204
    r = anonymous.put(url, content=data)
    assert r.status_code == 409 and error_code(r) == "UPLOAD_ALREADY_RECEIVED"


def test_upload_size_limits(owner: User) -> None:
    pid = new_project(owner)
    r = owner.post(
        f"/api/v1/projects/{pid}/uploads",
        json={"content_type": "image/jpeg", "size_bytes": 21 * 1024 * 1024},
    )
    assert r.status_code == 413 and error_code(r) == "FILE_TOO_LARGE"
    r = owner.post(
        f"/api/v1/projects/{pid}/uploads", json={"content_type": "image/heic", "size_bytes": 10}
    )
    assert r.status_code == 422


def test_body_larger_than_limit_is_cut_off(app: FastAPI, owner: User) -> None:
    pid = new_project(owner)
    ticket = start_upload(owner, pid, b"x" * 1000, "image/jpeg").json()
    big = b"\xff\xd8\xff" + b"0" * (21 * 1024 * 1024)
    r = new_client(app).put(ticket["upload_url"], content=big)
    assert r.status_code == 413 and error_code(r) == "FILE_TOO_LARGE"
    assert _stored_files(app) == []


def test_signed_download_url_rules(app: FastAPI, owner: User) -> None:
    pid = new_project(owner)
    image = upload_image(owner, pid, "good_front.jpg").json()
    url = image["links"]["thumbnail"]
    base, q = url.split("?")[0], _query(url)
    anonymous = new_client(app)
    assert anonymous.get(url).status_code == 200
    r = anonymous.get(f"{base}?expires={q['expires']}&signature={'a' * 64}")
    assert r.status_code == 403 and error_code(r) == "SIGNED_URL_INVALID"
    other = image["links"]["original"].split("?")[0]
    r = anonymous.get(f"{other}?expires={q['expires']}&signature={q['signature']}")
    assert r.status_code == 403  # a signature is bound to one asset
    exp, sig = Signer(DEV_STORAGE_SIGNING_KEY.encode()).sign("download", base.split("/")[-2], -1)
    r = anonymous.get(f"{base}?expires={exp}&signature={sig}")
    assert r.status_code == 403 and error_code(r) == "SIGNED_URL_EXPIRED"


# --------------------------------------------------------------------------- cleanup


def test_remove_image_deletes_files(app: FastAPI, owner: User, clean_state: str) -> None:
    pid = new_project(owner)
    keep = upload_image(owner, pid, "good_front.jpg", "front").json()
    gone = upload_image(owner, pid, "good_back.jpg", "back").json()
    assert len(_stored_files(app)) == 6
    assert _confirm(owner, pid, "multi").status_code == 204
    assert owner.delete(f"/api/v1/projects/{pid}/inputs/{gone['id']}").status_code == 204
    assert len(_stored_files(app)) == 3
    summary = _inputs(owner, pid)
    assert [i["id"] for i in summary["images"]] == [keep["id"]]
    assert summary["status"] == "draft"
    assert new_client(app).get(gone["links"]["thumbnail"]).status_code == 404
    # Replace = remove + upload: the freed role can be used again.
    assert upload_image(owner, pid, "good_back.jpg", "back").status_code == 201


def test_project_deletion_purges_all_files(app: FastAPI, owner: User, clean_state: str) -> None:
    pid = new_project(owner)
    image = upload_image(owner, pid, "good_front.jpg").json()
    data = (FIXTURE_IMAGES / "good_back.jpg").read_bytes()
    ticket = start_upload(owner, pid, data, "image/jpeg").json()
    assert owner.put(ticket["upload_url"], content=data).status_code == 204  # in quarantine
    assert len(_stored_files(app)) == 4

    assert owner.delete(f"/api/v1/projects/{pid}").status_code == 202
    assert _stored_files(app) == []
    assert new_client(app).get(image["links"]["original"]).status_code == 404
    with psycopg.connect(clean_state) as conn:
        statuses = {r[0] for r in conn.execute("SELECT status FROM assets")}
        uploads = {r[0] for r in conn.execute("SELECT status FROM uploads")}
        purged = conn.execute(
            "SELECT details->>'objects' FROM audit_events WHERE action = 'storage.objects_purged'"
        ).fetchall()
    assert statuses == {"purged"} and uploads == {"completed", "expired"}
    assert purged == [("3",)]


def test_maintenance_expires_stale_uploads(
    app: FastAPI, owner: User, clean_state: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    pid = new_project(owner)
    data = (FIXTURE_IMAGES / "good_front.jpg").read_bytes()
    ticket = start_upload(owner, pid, data, "image/jpeg").json()
    assert owner.put(ticket["upload_url"], content=data).status_code == 204
    assert len(_stored_files(app)) == 1
    with psycopg.connect(clean_state) as conn:
        conn.execute("UPDATE uploads SET expires_at = now() - interval '1 minute'")

    from image2mesh_api import maintenance  # noqa: PLC0415
    from image2mesh_api.config import get_settings  # noqa: PLC0415

    monkeypatch.setenv("DATABASE_URL", clean_state)
    monkeypatch.setenv("STORAGE_DIR", str(_storage(app)))
    get_settings.cache_clear()
    try:
        assert maintenance.cleanup() == {"uploads_expired": 1, "objects_purged": 0}
    finally:
        get_settings.cache_clear()
    assert _stored_files(app) == []
    r = owner.post(f"/api/v1/projects/{pid}/uploads/{ticket['upload_id']}/complete", json={})
    assert r.status_code == 409 and error_code(r) == "UPLOAD_ALREADY_PROCESSED"


# --------------------------------------------------------------------------- authorization


def test_roles_and_archived_projects(app: FastAPI, mailer: MemoryMailer, owner: User) -> None:
    member = make_user(app, mailer)
    add_member(app, mailer, owner, member, "member")
    pid = new_project(owner)
    assert upload_image(member, pid, "good_front.jpg").status_code == 201  # members may edit
    assert owner.patch(f"/api/v1/projects/{pid}", json={"status": "archived"}).status_code == 200
    r = start_upload(owner, pid, b"x" * 10, "image/jpeg")
    assert r.status_code == 409 and error_code(r) == "PROJECT_ARCHIVED"
    assert owner.get(f"/api/v1/projects/{pid}/inputs").status_code == 200  # still readable


def test_upload_cannot_be_completed_in_another_project(owner: User) -> None:
    pid, other = new_project(owner, "A"), new_project(owner, "B")
    data = (FIXTURE_IMAGES / "good_front.jpg").read_bytes()
    ticket = start_upload(owner, pid, data, "image/jpeg").json()
    assert owner.put(ticket["upload_url"], content=data).status_code == 204
    r = owner.post(f"/api/v1/projects/{other}/uploads/{ticket['upload_id']}/complete", json={})
    assert r.status_code == 404


def test_original_hash_is_recorded(owner: User, clean_state: str) -> None:
    pid = new_project(owner)
    upload_image(owner, pid, "good_front.jpg")
    expected = hashlib.sha256((FIXTURE_IMAGES / "good_front.jpg").read_bytes()).hexdigest()
    with psycopg.connect(clean_state) as conn:
        row = conn.execute("SELECT sha256 FROM assets WHERE kind = 'original'").fetchone()
    assert row == (expected,)
