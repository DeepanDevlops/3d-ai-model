"""Uploads and stored objects. Callers authorize first; this module never decides access.

Lifecycle of an upload:
    pending --PUT bytes--> received --validated--> completed (assets created)
                                    --invalid----> rejected  (quarantine deleted)
    pending/received --expiry or project deletion--> expired (quarantine deleted)

Purging: assets are first marked ``purge_pending`` inside the caller's transaction; the
objects are deleted after commit by ``purge_pending`` (retried by the maintenance command
if the process dies in between), then the rows are marked ``purged``.
"""

from __future__ import annotations

import hashlib
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import TypeAlias

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from image2mesh_api.db import UnitOfWork, utcnow
from image2mesh_api.errors import AppError, not_found
from image2mesh_api.modules.assets.models import Asset, Upload
from image2mesh_api.modules.audit import service as audit
from image2mesh_api.storage import ObjectStore, Signer

logger = logging.getLogger(__name__)

MAX_PENDING_UPLOADS_PER_PROJECT = 8

# Exported for type annotations in other modules (they may import only this service).
UploadRecord: TypeAlias = Upload
AssetRecord: TypeAlias = Asset


def project_prefix(workspace_id: uuid.UUID, project_id: uuid.UUID) -> str:
    return f"ws/{workspace_id}/projects/{project_id}"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


# --------------------------------------------------------------------------- uploads


def open_upload_count(db: Session, project_id: uuid.UUID) -> int:
    return int(
        db.execute(
            select(func.count())
            .select_from(Upload)
            .where(
                Upload.project_id == project_id,
                Upload.status.in_(["pending", "received"]),
                Upload.expires_at > utcnow(),
            )
        ).scalar_one()
    )


def create_upload(
    uow: UnitOfWork,
    *,
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    user_id: uuid.UUID,
    content_type: str,
    size: int,
    ttl_seconds: int,
) -> Upload:
    if open_upload_count(uow.db, project_id) >= MAX_PENDING_UPLOADS_PER_PROJECT:
        raise AppError(
            409,
            "TOO_MANY_PENDING_UPLOADS",
            "Too many uploads are in progress for this project. Finish or wait for them first.",
        )
    upload_id = uuid.uuid4()
    upload = Upload(
        id=upload_id,
        workspace_id=workspace_id,
        project_id=project_id,
        created_by=user_id,
        declared_content_type=content_type,
        declared_size=size,
        quarantine_key=f"{project_prefix(workspace_id, project_id)}/quarantine/{upload_id}",
        expires_at=utcnow() + timedelta(seconds=ttl_seconds),
    )
    uow.db.add(upload)
    uow.db.flush()
    return upload


def receive(db: Session, store: ObjectStore, upload_id: uuid.UUID, source: Path) -> Upload:
    """Store PUT bytes in quarantine. The signature has already been verified by the router."""
    upload = db.execute(
        select(Upload).where(Upload.id == upload_id).with_for_update()
    ).scalar_one_or_none()
    if upload is None:
        raise not_found()
    if upload.status != "pending":
        raise AppError(409, "UPLOAD_ALREADY_RECEIVED", "This upload link has already been used.")
    if upload.expires_at <= utcnow():
        raise AppError(403, "SIGNED_URL_EXPIRED", "This upload link has expired.")
    size = source.stat().st_size
    if size != upload.declared_size:
        raise AppError(
            400,
            "UPLOAD_SIZE_MISMATCH",
            "The uploaded file size does not match the size declared when the upload started.",
        )
    store.put_file(upload.quarantine_key, source)
    upload.status = "received"
    upload.received_size = size
    upload.sha256 = sha256_file(source)
    return upload


def load_received(db: Session, project_id: uuid.UUID, upload_id: uuid.UUID) -> Upload:
    upload = db.execute(
        select(Upload)
        .where(Upload.id == upload_id, Upload.project_id == project_id)
        .with_for_update()
    ).scalar_one_or_none()
    if upload is None:
        raise not_found()
    if upload.status == "pending":
        raise AppError(409, "UPLOAD_NOT_RECEIVED", "No file has been uploaded for this upload yet.")
    if upload.status != "received":
        raise AppError(409, "UPLOAD_ALREADY_PROCESSED", "This upload has already been processed.")
    return upload


def finish_rejected(store: ObjectStore, upload: Upload, code: str) -> None:
    store.delete(upload.quarantine_key)
    upload.status = "rejected"
    upload.rejection_code = code
    upload.finished_at = utcnow()


@dataclass(frozen=True)
class StoredImage:
    original: Asset
    normalized: Asset
    thumbnail: Asset


def promote(
    db: Session,
    store: ObjectStore,
    upload: Upload,
    *,
    image_id: uuid.UUID,
    original_content_type: str,
    normalized: Path,
    thumbnail: Path,
) -> StoredImage:
    """Move the quarantined original and the derived files to their permanent keys."""
    base = f"{project_prefix(upload.workspace_id, upload.project_id)}/images/{image_id}"
    quarantine = store.local_path(upload.quarantine_key)
    if quarantine is None:  # pragma: no cover - only the local backend exists in Phase 3
        raise RuntimeError("promote() needs a backend with local paths")

    def put(kind: str, key: str, path: Path, content_type: str) -> Asset:
        size = store.put_file(key, path)
        asset = Asset(
            workspace_id=upload.workspace_id,
            project_id=upload.project_id,
            kind=kind,
            storage_key=key,
            content_type=content_type,
            size_bytes=size,
            sha256=sha256_file(path),
        )
        db.add(asset)
        return asset

    stored = StoredImage(
        original=put("original", f"{base}/original", quarantine, original_content_type),
        normalized=put("normalized", f"{base}/normalized.png", normalized, "image/png"),
        thumbnail=put("thumbnail", f"{base}/thumbnail.webp", thumbnail, "image/webp"),
    )
    store.delete(upload.quarantine_key)
    upload.status = "completed"
    upload.finished_at = utcnow()
    db.flush()
    return stored


def expire_uploads(
    db: Session,
    store: ObjectStore,
    *,
    project_id: uuid.UUID | None = None,
    now: datetime | None = None,
) -> int:
    """Expire open uploads that are past their deadline (or all of one project's)."""
    now = now or utcnow()
    stmt = select(Upload).where(Upload.status.in_(["pending", "received"]))
    stmt = (
        stmt.where(Upload.project_id == project_id)
        if project_id is not None
        else stmt.where(Upload.expires_at <= now)
    )
    uploads = list(db.execute(stmt.with_for_update(skip_locked=True)).scalars())
    for upload in uploads:
        store.delete(upload.quarantine_key)
        upload.status = "expired"
        upload.finished_at = now
    return len(uploads)


# --------------------------------------------------------------------------- assets


def get_stored(db: Session, asset_id: uuid.UUID) -> Asset:
    asset = db.get(Asset, asset_id)
    if asset is None or asset.status != "stored":
        raise not_found()
    return asset


def mark_for_purge(db: Session, asset_ids: list[uuid.UUID]) -> None:
    if asset_ids:
        db.execute(
            update(Asset)
            .where(Asset.id.in_(asset_ids), Asset.status == "stored")
            .values(status="purge_pending")
        )


def mark_project_for_purge(db: Session, project_id: uuid.UUID) -> None:
    db.execute(
        update(Asset)
        .where(Asset.project_id == project_id, Asset.status == "stored")
        .values(status="purge_pending")
    )
    # Open uploads of a deleted project can never complete; expire them now.
    db.execute(
        update(Upload)
        .where(Upload.project_id == project_id, Upload.status.in_(["pending", "received"]))
        .values(expires_at=utcnow())
    )


def purge_pending(
    db: Session,
    store: ObjectStore,
    *,
    project_id: uuid.UUID | None = None,
    request_id: str | None = None,
    limit: int = 500,
) -> int:
    """Delete objects of assets marked purge_pending; audit one event per project."""
    stmt = select(Asset).where(Asset.status == "purge_pending")
    if project_id is not None:
        stmt = stmt.where(Asset.project_id == project_id)
    assets = list(db.execute(stmt.limit(limit).with_for_update(skip_locked=True)).scalars())
    per_project: dict[tuple[uuid.UUID, uuid.UUID], int] = {}
    now = utcnow()
    for asset in assets:
        store.delete(asset.storage_key)
        asset.status = "purged"
        asset.purged_at = now
        key = (asset.workspace_id, asset.project_id)
        per_project[key] = per_project.get(key, 0) + 1
    for (workspace_id, pid), count in per_project.items():
        audit.record(
            db,
            "storage.objects_purged",
            workspace_id=workspace_id,
            target_type="project",
            target_id=pid,
            request_id=request_id,
            details={"objects": count},
        )
    return len(assets)


def signed_content_url(signer: Signer, api_public_url: str, asset_id: uuid.UUID, ttl: int) -> str:
    expires, signature = signer.sign("download", str(asset_id), ttl)
    return (
        f"{api_public_url.rstrip('/')}/api/v1/assets/{asset_id}/content"
        f"?expires={expires}&signature={signature}"
    )


def signed_upload_url(
    signer: Signer, api_public_url: str, upload: Upload, ttl: int
) -> tuple[str, int]:
    expires, signature = signer.sign("upload", str(upload.id), ttl)
    url = (
        f"{api_public_url.rstrip('/')}/api/v1/uploads/{upload.id}"
        f"?expires={expires}&signature={signature}"
    )
    return url, expires


# --------------------------------------------------------------------------- job outputs

JOB_ARTIFACT_FILES = {
    "raw_mesh": ("raw.obj", "model/obj"),
    "print_stl": ("print.stl", "model/stl"),
    "preview_glb": ("preview.glb", "model/gltf-binary"),
}


def store_job_artifact(
    db: Session,
    store: ObjectStore,
    *,
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    job_id: uuid.UUID,
    kind: str,
    source: Path,
) -> Asset:
    """Store one job output under a server-generated key. Re-uploading the same kind (a
    retried attempt) marks the previous object for purging rather than overwriting it."""
    filename, content_type = JOB_ARTIFACT_FILES[kind]
    previous = job_artifact(db, job_id, kind)
    if previous is not None:
        previous.status = "purge_pending"
        db.flush()
    key = f"{project_prefix(workspace_id, project_id)}/jobs/{job_id}/{uuid.uuid4()}/{filename}"
    size = store.put_file(key, source)
    asset = Asset(
        workspace_id=workspace_id,
        project_id=project_id,
        job_id=job_id,
        kind=kind,
        storage_key=key,
        content_type=content_type,
        size_bytes=size,
        sha256=sha256_file(source),
    )
    db.add(asset)
    db.flush()
    return asset


def job_artifact(db: Session, job_id: uuid.UUID, kind: str) -> Asset | None:
    return db.execute(
        select(Asset).where(Asset.job_id == job_id, Asset.kind == kind, Asset.status == "stored")
    ).scalar_one_or_none()


def signed_content_path(signer: Signer, asset_id: uuid.UUID, ttl: int) -> str:
    """Same as signed_content_url without the host, for workers that use their own API URL."""
    expires, signature = signer.sign("download", str(asset_id), ttl)
    return f"/api/v1/assets/{asset_id}/content?expires={expires}&signature={signature}"
