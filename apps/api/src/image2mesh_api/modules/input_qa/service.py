"""Project inputs: upload tickets, preflight, view roles, and confirmation (IN-01..IN-08).

Authorization: every function starts with ``projects.service.require_project`` (VIEW for
reads, EDIT_PROJECT for changes), which answers 404 for projects in other workspaces.

Override rule (IN-08): only *advisory* issues can be acknowledged. Acknowledging a blocking
issue is refused, and confirmation fails while any blocking issue remains.
"""

from __future__ import annotations

import shutil
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from image2mesh_api.db import UnitOfWork, utcnow
from image2mesh_api.errors import AppError, not_found
from image2mesh_api.modules.assets import service as assets
from image2mesh_api.modules.audit import service as audit
from image2mesh_api.modules.identity.service import Authenticated
from image2mesh_api.modules.input_qa import crossview
from image2mesh_api.modules.input_qa.models import InputImage, InputSet
from image2mesh_api.modules.input_qa.preflight import Preflight
from image2mesh_api.modules.projects import service as projects
from image2mesh_api.modules.workspaces.roles import Action
from image2mesh_api.storage import ObjectStore
from image2mesh_contracts import ImageAnalysis, Severity

MAX_IMAGES = crossview.MAX_IMAGES


def _active_images(db: Session, project_id: uuid.UUID) -> list[InputImage]:
    return list(
        db.execute(
            select(InputImage)
            .where(InputImage.project_id == project_id, InputImage.status == "active")
            .order_by(InputImage.created_at, InputImage.id)
        ).scalars()
    )


def _input_set(db: Session, workspace_id: uuid.UUID, project_id: uuid.UUID) -> InputSet:
    row = db.execute(
        select(InputSet).where(InputSet.project_id == project_id).with_for_update()
    ).scalar_one_or_none()
    if row is None:
        row = InputSet(project_id=project_id, workspace_id=workspace_id, acknowledged=[])
        db.add(row)
        db.flush()
    return row


def _reset_to_draft(db: Session, workspace_id: uuid.UUID, project_id: uuid.UUID) -> None:
    """Any change to the images invalidates an earlier confirmation and acknowledgements."""
    row = _input_set(db, workspace_id, project_id)
    row.status = "draft"
    row.mode = None
    row.acknowledged = []
    row.confirmed_at = None
    row.confirmed_by = None


def _audit(
    uow: UnitOfWork,
    auth: Authenticated,
    action: str,
    workspace_id: uuid.UUID,
    target_id: uuid.UUID,
    details: dict[str, object] | None = None,
) -> None:
    audit.record(
        uow.db,
        action,
        actor_user_id=auth.user_id,
        workspace_id=workspace_id,
        target_type="project",
        target_id=target_id,
        request_id=uow.request_id,
        details=details,
    )


# --------------------------------------------------------------------------- uploads


def start_upload(
    uow: UnitOfWork,
    auth: Authenticated,
    project_id: uuid.UUID,
    *,
    content_type: str,
    size: int,
    max_bytes: int,
    ttl_seconds: int,
) -> assets.UploadRecord:
    project = projects.require_project(uow.db, auth, project_id, Action.EDIT_PROJECT)
    if size > max_bytes:
        raise AppError(
            413,
            "FILE_TOO_LARGE",
            f"Files larger than {max_bytes // 1_048_576} MB are not accepted.",
        )
    if len(_active_images(uow.db, project.id)) >= MAX_IMAGES:
        raise AppError(
            409,
            "INPUT_LIMIT_REACHED",
            f"A project can have at most {MAX_IMAGES} images. Remove one to add another.",
        )
    return assets.create_upload(
        uow,
        workspace_id=project.workspace_id,
        project_id=project.id,
        user_id=auth.user_id,
        content_type=content_type,
        size=size,
        ttl_seconds=ttl_seconds,
    )


@dataclass(frozen=True)
class CompleteRequest:
    upload_id: uuid.UUID
    view_role: str | None
    filename: str | None


def complete_upload(
    uow: UnitOfWork,
    auth: Authenticated,
    project_id: uuid.UUID,
    request: CompleteRequest,
    *,
    store: ObjectStore,
    preflight: Preflight,
    scratch_root: Path,
) -> InputImage:
    """Validate the received bytes in the sandbox and, if accepted, store the image.

    A rejected file is audited and its quarantined bytes deleted; the rejection is
    committed before the error is raised so the upload cannot be retried.
    """
    db = uow.db
    project = projects.require_project(db, auth, project_id, Action.EDIT_PROJECT)
    upload = assets.load_received(db, project.id, request.upload_id)
    source = store.local_path(upload.quarantine_key)
    if source is None:  # pragma: no cover - only the local backend exists in Phase 3
        raise RuntimeError("complete_upload() needs a backend with local paths")

    scratch_root.mkdir(parents=True, exist_ok=True, mode=0o700)
    scratch = Path(tempfile.mkdtemp(dir=scratch_root, prefix="pf-"))
    try:
        result = preflight.run(source, scratch / "out")
        if not isinstance(result, ImageAnalysis):
            assets.finish_rejected(store, upload, result.code)
            _audit(
                uow,
                auth,
                "input_image.rejected",
                project.workspace_id,
                project.id,
                {"upload_id": str(upload.id), "code": result.code},
            )
            uow.commit()
            raise AppError(422, result.code, f"{result.message} {result.action}")
        return _accept(uow, auth, project, upload, result, request, store, scratch / "out")
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def _accept(
    uow: UnitOfWork,
    auth: Authenticated,
    project: projects.ProjectRecord,
    upload: assets.UploadRecord,
    result: ImageAnalysis,
    request: CompleteRequest,
    store: ObjectStore,
    out_dir: Path,
) -> InputImage:
    db = uow.db
    images = _active_images(db, project.id)
    if len(images) >= MAX_IMAGES:
        assets.finish_rejected(store, upload, "INPUT_LIMIT_REACHED")
        uow.commit()
        raise AppError(
            409, "INPUT_LIMIT_REACHED", f"A project can have at most {MAX_IMAGES} images."
        )
    if any(i.sha256 == upload.sha256 for i in images):
        assets.finish_rejected(store, upload, "DUPLICATE_IMAGE")
        uow.commit()
        raise AppError(
            409,
            "DUPLICATE_IMAGE",
            "This exact file is already in the project. Upload a different view.",
        )
    if request.view_role is not None and any(i.view_role == request.view_role for i in images):
        raise AppError(
            409, "VIEW_ROLE_TAKEN", f"Another image is already labelled '{request.view_role}'."
        )
    image_id = uuid.uuid4()
    stored = assets.promote(
        db,
        store,
        upload,
        image_id=image_id,
        original_content_type=f"image/{result.metrics.source_format.lower()}",
        normalized=out_dir / result.normalized_file,
        thumbnail=out_dir / result.thumbnail_file,
    )
    image = InputImage(
        id=image_id,
        workspace_id=project.workspace_id,
        project_id=project.id,
        upload_id=upload.id,
        original_asset_id=stored.original.id,
        normalized_asset_id=stored.normalized.id,
        thumbnail_asset_id=stored.thumbnail.id,
        original_filename=request.filename,
        sha256=upload.sha256 or "",
        width=result.metrics.width,
        height=result.metrics.height,
        view_role=request.view_role,
        analysis=result.model_dump(mode="json"),
        created_by=auth.user_id,
    )
    db.add(image)
    _reset_to_draft(db, project.workspace_id, project.id)
    _audit(
        uow,
        auth,
        "input_image.added",
        project.workspace_id,
        project.id,
        {"image_id": str(image_id), "view_role": request.view_role},
    )
    db.flush()
    db.refresh(image)
    return image


# --------------------------------------------------------------------------- images


def _load_image(db: Session, project_id: uuid.UUID, image_id: uuid.UUID) -> InputImage:
    image = db.execute(
        select(InputImage)
        .where(
            InputImage.id == image_id,
            InputImage.project_id == project_id,
            InputImage.status == "active",
        )
        .with_for_update()
    ).scalar_one_or_none()
    if image is None:
        raise not_found()
    return image


def set_view_role(
    uow: UnitOfWork,
    auth: Authenticated,
    project_id: uuid.UUID,
    image_id: uuid.UUID,
    view_role: str | None,
) -> None:
    project = projects.require_project(uow.db, auth, project_id, Action.EDIT_PROJECT)
    image = _load_image(uow.db, project.id, image_id)
    if image.view_role == view_role:
        return
    image.view_role = view_role
    try:
        uow.db.flush()
    except IntegrityError as exc:
        raise AppError(
            409, "VIEW_ROLE_TAKEN", f"Another image is already labelled '{view_role}'."
        ) from exc
    _reset_to_draft(uow.db, project.workspace_id, project.id)
    _audit(
        uow,
        auth,
        "input_image.role_changed",
        project.workspace_id,
        project.id,
        {"image_id": str(image_id), "view_role": view_role},
    )


def remove_image(
    uow: UnitOfWork, auth: Authenticated, project_id: uuid.UUID, image_id: uuid.UUID
) -> None:
    """Soft-remove the image and mark its stored files for purging (after commit)."""
    project = projects.require_project(uow.db, auth, project_id, Action.EDIT_PROJECT)
    image = _load_image(uow.db, project.id, image_id)
    image.status = "removed"
    image.view_role = None
    image.removed_at = utcnow()
    assets.mark_for_purge(
        uow.db, [image.original_asset_id, image.normalized_asset_id, image.thumbnail_asset_id]
    )
    _reset_to_draft(uow.db, project.workspace_id, project.id)
    _audit(
        uow,
        auth,
        "input_image.removed",
        project.workspace_id,
        project.id,
        {"image_id": str(image_id)},
    )


# --------------------------------------------------------------------------- summary


@dataclass(frozen=True)
class Summary:
    project_id: uuid.UUID
    input_set: InputSet | None
    mode: str
    images: list[InputImage]
    issues: list[crossview.KeyedIssue]

    @property
    def can_confirm(self) -> bool:
        return not any(k.issue.severity is Severity.BLOCKING for k in self.issues)


def _label(image: InputImage, index: int) -> str:
    return f"the {image.view_role} view" if image.view_role else f"image {index + 1}"


def _evaluate(images: list[InputImage], mode: str) -> list[crossview.KeyedIssue]:
    facts = [
        crossview.facts_from_analysis(i.id, _label(i, n), i.view_role, i.analysis)
        for n, i in enumerate(images)
    ]
    return crossview.evaluate(facts, mode)


def summary(db: Session, auth: Authenticated, project_id: uuid.UUID) -> Summary:
    project = projects.require_project(db, auth, project_id, Action.VIEW_WORKSPACE)
    images = _active_images(db, project.id)
    input_set = db.get(InputSet, project.id)
    mode = (input_set.mode if input_set and input_set.mode else None) or (
        "single" if len(images) <= 1 else "multi"
    )
    return Summary(project.id, input_set, mode, images, _evaluate(images, mode))


def confirm(
    uow: UnitOfWork,
    auth: Authenticated,
    project_id: uuid.UUID,
    *,
    mode: str,
    acknowledged: list[str],
) -> None:
    project = projects.require_project(uow.db, auth, project_id, Action.EDIT_PROJECT)
    images = _active_images(uow.db, project.id)
    issues = {k.key: k for k in _evaluate(images, mode)}
    acks = sorted(set(acknowledged))
    unknown = [a for a in acks if a not in issues]
    if unknown:
        raise AppError(
            422,
            "UNKNOWN_ACKNOWLEDGEMENT",
            "Some acknowledged warnings no longer apply. Reload the inputs and review again.",
        )
    if any(issues[a].issue.severity is not Severity.ADVISORY for a in acks):
        raise AppError(
            422,
            "BLOCKING_ISSUE_NOT_OVERRIDABLE",
            "Only advisory warnings can be acknowledged; blocking problems must be fixed.",
        )
    blocking = [k for k in issues.values() if k.issue.severity is Severity.BLOCKING]
    if blocking:
        raise AppError(
            409,
            "INPUTS_BLOCKED",
            f"{len(blocking)} blocking problem(s) must be fixed first: "
            + ", ".join(sorted({k.issue.code for k in blocking}))
            + ".",
        )
    pending = [
        k for k in issues.values() if k.issue.severity is Severity.ADVISORY and k.key not in acks
    ]
    if pending:
        raise AppError(
            409,
            "WARNINGS_NOT_ACKNOWLEDGED",
            f"Review and acknowledge {len(pending)} warning(s) before confirming.",
        )
    row = _input_set(uow.db, project.workspace_id, project.id)
    row.status = "confirmed"
    row.mode = mode
    row.acknowledged = acks
    row.revision = row.revision + 1
    row.confirmed_at = utcnow()
    row.confirmed_by = auth.user_id
    _audit(
        uow,
        auth,
        "inputs.confirmed",
        project.workspace_id,
        project.id,
        {"mode": mode, "images": len(images), "acknowledged": acks},
    )
