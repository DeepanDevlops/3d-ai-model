"""/api/v1/projects/{project_id}/uploads and /inputs endpoints (session-authenticated)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Request, status
from fastapi.responses import Response

from image2mesh_api.config import Settings
from image2mesh_api.db import UowDep
from image2mesh_api.modules.assets import service as assets
from image2mesh_api.modules.assets.deps import SignerDep, StoreDep
from image2mesh_api.modules.identity.deps import CurrentUser
from image2mesh_api.modules.input_qa import service
from image2mesh_api.modules.input_qa.models import InputImage
from image2mesh_api.modules.input_qa.preflight import Preflight
from image2mesh_api.modules.input_qa.schemas import (
    ImageLinks,
    InputConfirm,
    InputImageOut,
    InputSummary,
    IssueOut,
    UploadComplete,
    UploadCreate,
    UploadTicket,
    ViewRole,
    ViewRoleUpdate,
)
from image2mesh_api.ratelimit import Limit, RateLimiter
from image2mesh_api.storage import Signer
from image2mesh_contracts import ImageAnalysis

router = APIRouter(prefix="/api/v1/projects/{project_id}", tags=["inputs"])

UPLOADS_PER_USER = Limit("upload_start_user", 120, 3600)
COMPLETIONS_PER_USER = Limit("upload_complete_user", 120, 3600)

_ROLES: dict[str, ViewRole] = {
    "front": "front",
    "back": "back",
    "left": "left",
    "right": "right",
    "top": "top",
    "bottom": "bottom",
}


def _settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def _limiter(request: Request) -> RateLimiter:
    limiter: RateLimiter = request.app.state.rate_limiter
    return limiter


def _image_out(image: InputImage, signer: Signer, settings: Settings) -> InputImageOut:
    analysis = ImageAnalysis.model_validate(image.analysis)
    ttl = settings.download_url_ttl_seconds

    def link(asset_id: uuid.UUID) -> str:
        return assets.signed_content_url(signer, settings.api_public_url, asset_id, ttl)

    return InputImageOut(
        id=image.id,
        view_role=_ROLES.get(image.view_role or ""),
        original_filename=image.original_filename,
        width=image.width,
        height=image.height,
        metrics=analysis.metrics,
        subject=analysis.subject,
        links=ImageLinks(
            thumbnail=link(image.thumbnail_asset_id),
            normalized=link(image.normalized_asset_id),
            original=link(image.original_asset_id),
            expires_in_seconds=ttl,
        ),
        created_at=image.created_at,
    )


@router.post("/uploads", status_code=status.HTTP_201_CREATED, response_model=UploadTicket)
def start_upload(
    project_id: uuid.UUID,
    body: UploadCreate,
    request: Request,
    auth: CurrentUser,
    uow: UowDep,
    signer: SignerDep,
) -> UploadTicket:
    settings = _settings(request)
    _limiter(request).hit(UPLOADS_PER_USER, str(auth.user_id))
    upload = service.start_upload(
        uow,
        auth,
        project_id,
        content_type=body.content_type,
        size=body.size_bytes,
        max_bytes=settings.upload_max_bytes,
        ttl_seconds=settings.upload_url_ttl_seconds,
    )
    uow.commit()
    url, expires = assets.signed_upload_url(
        signer, settings.api_public_url, upload, settings.upload_url_ttl_seconds
    )
    return UploadTicket(
        upload_id=upload.id,
        upload_url=url,
        headers={"Content-Type": body.content_type},
        expires_at=datetime.fromtimestamp(expires, tz=timezone.utc),
        max_bytes=settings.upload_max_bytes,
    )


@router.post(
    "/uploads/{upload_id}/complete",
    status_code=status.HTTP_201_CREATED,
    response_model=InputImageOut,
)
def complete_upload(
    project_id: uuid.UUID,
    upload_id: uuid.UUID,
    body: UploadComplete,
    request: Request,
    auth: CurrentUser,
    uow: UowDep,
    store: StoreDep,
    signer: SignerDep,
) -> InputImageOut:
    settings = _settings(request)
    _limiter(request).hit(COMPLETIONS_PER_USER, str(auth.user_id))
    preflight: Preflight = request.app.state.preflight
    image = service.complete_upload(
        uow,
        auth,
        project_id,
        service.CompleteRequest(upload_id, body.view_role, body.filename),
        store=store,
        preflight=preflight,
        scratch_root=settings.storage_dir / ".scratch",
    )
    uow.commit()
    return _image_out(image, signer, settings)


@router.get("/inputs", response_model=InputSummary)
def get_inputs(
    project_id: uuid.UUID, request: Request, auth: CurrentUser, uow: UowDep, signer: SignerDep
) -> InputSummary:
    settings = _settings(request)
    s = service.summary(uow.db, auth, project_id)
    return InputSummary(
        project_id=s.project_id,
        status="confirmed" if s.input_set and s.input_set.status == "confirmed" else "draft",
        mode="single" if s.mode == "single" else "multi",
        confirmed_at=s.input_set.confirmed_at if s.input_set else None,
        images=[_image_out(i, signer, settings) for i in s.images],
        issues=[
            IssueOut(
                key=k.key,
                code=k.issue.code,
                severity=k.issue.severity,
                overridable=k.issue.overridable,
                message=k.issue.message,
                action=k.issue.action,
                image_ids=list(k.image_ids),
                metric=k.issue.metric,
            )
            for k in s.issues
        ],
        acknowledged_warnings=list(s.input_set.acknowledged) if s.input_set else [],
        can_confirm=s.can_confirm,
    )


@router.patch("/inputs/{image_id}", status_code=status.HTTP_204_NO_CONTENT)
def update_input(
    project_id: uuid.UUID,
    image_id: uuid.UUID,
    body: ViewRoleUpdate,
    auth: CurrentUser,
    uow: UowDep,
) -> Response:
    service.set_view_role(uow, auth, project_id, image_id, body.view_role)
    uow.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/inputs/{image_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_input(
    project_id: uuid.UUID, image_id: uuid.UUID, auth: CurrentUser, uow: UowDep, store: StoreDep
) -> Response:
    service.remove_image(uow, auth, project_id, image_id)
    uow.commit()
    # Delete the stored files now; if this fails the maintenance command retries it.
    assets.purge_pending(uow.db, store, project_id=project_id, request_id=uow.request_id)
    uow.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/inputs/confirm", status_code=status.HTTP_204_NO_CONTENT)
def confirm_inputs(
    project_id: uuid.UUID, body: InputConfirm, auth: CurrentUser, uow: UowDep
) -> Response:
    service.confirm(uow, auth, project_id, mode=body.mode, acknowledged=body.acknowledged_warnings)
    uow.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
