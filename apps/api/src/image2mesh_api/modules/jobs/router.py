"""Jobs HTTP routes.

- ``/api/v1/...``: users (session cookie, tenant-scoped, 404 for foreign jobs).
- ``/internal/v1/jobs/...``: workers (bearer token per worker kind, D-49). Never user data
  beyond what the job needs; never reachable with a session cookie.
- ``/api/v1/admin/jobs/...``: platform admins (dead-letter inspection and retry).
"""

from __future__ import annotations

import logging
import os
import tempfile
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, TypeVar

from fastapi import APIRouter, Header, Request, Response, status
from fastapi.concurrency import run_in_threadpool

from image2mesh_api.config import Settings
from image2mesh_api.db import UnitOfWork, UowDep, utcnow
from image2mesh_api.errors import AppError
from image2mesh_api.health import DependencyProbes
from image2mesh_api.modules.assets import service as assets
from image2mesh_api.modules.assets.deps import SignerDep, StoreDep
from image2mesh_api.modules.identity.deps import CurrentUser, PlatformAdmin
from image2mesh_api.modules.jobs import service, state
from image2mesh_api.modules.jobs.deps import DispatcherDep, WorkerStage
from image2mesh_api.modules.jobs.dispatch import Dispatcher
from image2mesh_api.modules.jobs.schemas import (
    CreateJobRequest,
    JobErrorOut,
    JobEventOut,
    JobListOut,
    JobOut,
    JobResultOut,
)
from image2mesh_api.modules.jobs.validate import check_artifact
from image2mesh_api.storage import Signer
from image2mesh_contracts import (
    ArtifactName,
    Claim,
    ClaimRequest,
    CompleteBody,
    FailBody,
    JobStatus,
    LeaseBody,
    LeaseState,
    PrintSettings,
    ProgressBody,
    Purpose,
    QualityReport,
    Structure,
    WorkerHeartbeat,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1", tags=["jobs"])
internal_router = APIRouter(prefix="/internal/v1/jobs", tags=["internal"])
admin_router = APIRouter(prefix="/api/v1/admin/jobs", tags=["admin"])

IdempotencyKey = Annotated[
    str,
    Header(alias="Idempotency-Key", min_length=8, max_length=100, pattern=r"^[A-Za-z0-9_.:-]+$"),
]
LeaseToken = Annotated[str, Header(alias="X-Lease-Token", min_length=32, max_length=100)]

T = TypeVar("T")


def _settings(request: Request) -> Settings:
    value: Settings = request.app.state.settings
    return value


def _commit_and_send(uow: UnitOfWork, out: service.Outbox, dispatcher: Dispatcher) -> None:
    uow.commit()
    dispatcher.send(out.dispatches)


def _keeping(uow: UnitOfWork, fn: Callable[[], T]) -> T:
    """Run a worker-side service call; commit state changes that come with a KeepChangesError
    error (e.g. a job cancelled because its project was deleted) before answering."""
    try:
        return fn()
    except service.KeepChangesError:
        uow.commit()
        raise


# =========================================================================== users


def _job_out(job: service.JobRecord, events: list[service.EventRecord] | None = None) -> JobOut:
    current = JobStatus(job.status)
    error = None
    if job.error_code is not None:
        error = JobErrorOut(
            code=job.error_code,
            message=job.error_message or "",
            retryable=bool(job.error_retryable),
        )
    return JobOut(
        id=job.id,
        project_id=job.project_id,
        status=current,
        stage=job.stage if current not in state.TERMINAL else None,
        purpose=Purpose(job.purpose),
        structure=Structure(job.structure),
        settings=PrintSettings.model_validate(job.settings),
        model_id=job.model_id,
        model_version=job.model_version,
        is_mock=job.is_mock,
        route_warnings=list(job.route.get("warnings", [])),
        stage_attempts=job.stage_attempts,
        max_attempts=job.max_attempts,
        retry_count=job.retry_count,
        retry_at=job.not_before if current not in state.TERMINAL else None,
        error=error,
        dead_lettered=job.dead_lettered_at is not None,
        can_cancel=current not in state.TERMINAL,
        can_retry=current is JobStatus.FAILED and job.error_code not in state.NOT_RETRYABLE_BY_USER,
        created_at=job.created_at,
        updated_at=job.updated_at,
        finished_at=job.finished_at,
        events=[
            JobEventOut(
                seq=e.seq,
                at=e.at,
                from_status=JobStatus(e.from_status) if e.from_status else None,
                to_status=JobStatus(e.to_status),
                stage=e.stage,
                attempt=e.attempt,
                code=e.code,
            )
            for e in events or []
        ],
    )


def _heartbeats(probes: DependencyProbes) -> list[WorkerHeartbeat] | None:
    try:
        return probes.inference_workers()
    except Exception:  # Redis trouble: "worker status unknown", never guessed capacity
        logger.warning("worker heartbeat read failed", exc_info=True)
        return None


@router.post("/projects/{project_id}/jobs", response_model=JobOut, status_code=201)
def create_job(
    project_id: uuid.UUID,
    body: CreateJobRequest,
    auth: CurrentUser,
    uow: UowDep,
    dispatcher: DispatcherDep,
    request: Request,
    response: Response,
    idempotency_key: IdempotencyKey,
) -> JobOut:
    out = service.Outbox()
    job, created = service.create(
        uow,
        auth,
        project_id,
        service.CreateRequest(
            purpose=body.purpose,
            structure=body.structure,
            preferred_model_id=body.preferred_model_id,
            settings=body.settings,
            idempotency_key=idempotency_key,
        ),
        settings=_settings(request),
        heartbeats=_heartbeats(request.app.state.probes),
        now=utcnow(),
        out=out,
    )
    _commit_and_send(uow, out, dispatcher)
    if not created:
        response.status_code = status.HTTP_200_OK
    return _job_out(job, service.events(uow.db, job.id))


@router.get("/projects/{project_id}/jobs", response_model=JobListOut)
def list_jobs(project_id: uuid.UUID, auth: CurrentUser, uow: UowDep) -> JobListOut:
    return JobListOut(
        items=[_job_out(j) for j in service.list_for_project(uow.db, auth, project_id)]
    )


@router.get("/jobs/{job_id}", response_model=JobOut)
def get_job(job_id: uuid.UUID, auth: CurrentUser, uow: UowDep) -> JobOut:
    job = service.get(uow.db, auth, job_id)
    return _job_out(job, service.events(uow.db, job.id))


@router.post("/jobs/{job_id}/cancel", response_model=JobOut)
def cancel_job(job_id: uuid.UUID, auth: CurrentUser, uow: UowDep) -> JobOut:
    job = service.cancel(uow, auth, job_id, utcnow())
    uow.commit()
    return _job_out(job, service.events(uow.db, job.id))


@router.post("/jobs/{job_id}/retry", response_model=JobOut)
def retry_job(
    job_id: uuid.UUID, auth: CurrentUser, uow: UowDep, dispatcher: DispatcherDep
) -> JobOut:
    out = service.Outbox()
    job = service.retry(uow, auth, job_id, utcnow(), out)
    _commit_and_send(uow, out, dispatcher)
    return _job_out(job, service.events(uow.db, job.id))


RESULT_NOTES = [
    "STL holds geometry only: no names, colours, materials or part hierarchy.",
    "Dimensions are in millimetres, scaled so the longest side matches your setting.",
    "Checks describe this mesh only. They do not measure how closely it matches your photos.",
]
MOCK_NOTE = "Made by a development mock engine (a test cube), not by an AI model."


@router.get("/jobs/{job_id}/result", response_model=JobResultOut)
def job_result(
    job_id: uuid.UUID, auth: CurrentUser, uow: UowDep, signer: SignerDep, request: Request
) -> JobResultOut:
    job = service.get(uow.db, auth, job_id)
    settings = _settings(request)
    row = service.report(uow.db, job.id)
    report = QualityReport.model_validate(row.report) if row is not None else None
    succeeded = JobStatus(job.status) is JobStatus.SUCCEEDED
    stl = service.artifact(uow.db, job.id, "print_stl") if succeeded else None
    glb = service.artifact(uow.db, job.id, "preview_glb") if succeeded else None
    if succeeded and (stl is None or glb is None):
        raise AppError(409, "RESULT_UNAVAILABLE", "The result files are no longer stored.")

    def url(asset: assets.AssetRecord | None) -> str | None:
        return _signed(signer, settings, asset.id) if asset is not None else None

    notes = list(RESULT_NOTES)
    if job.is_mock:
        notes.insert(0, MOCK_NOTE)
    return JobResultOut(
        job_id=job.id,
        status=JobStatus(job.status),
        report=report,
        preview_glb_url=url(glb),
        print_stl_url=url(stl),
        print_stl_bytes=stl.size_bytes if stl else None,
        print_stl_sha256=stl.sha256 if stl else None,
        is_mock=job.is_mock,
        model_id=job.model_id,
        model_version=job.model_version,
        provenance=job.provenance,
        notes=notes,
    )


def _signed(signer: Signer, settings: Settings, asset_id: uuid.UUID) -> str:
    return assets.signed_content_url(
        signer, settings.api_public_url, asset_id, settings.download_url_ttl_seconds
    )


# =========================================================================== workers


@internal_router.post("/{job_id}/claim", response_model=Claim)
def claim(
    job_id: uuid.UUID,
    body: ClaimRequest,
    kind: WorkerStage,
    uow: UowDep,
    signer: SignerDep,
    request: Request,
) -> Claim:
    result = _keeping(
        uow,
        lambda: service.claim(
            uow.db, kind, job_id, body, settings=_settings(request), signer=signer, now=utcnow()
        ),
    )
    uow.commit()
    return result


@internal_router.post("/{job_id}/heartbeat", response_model=LeaseState)
def heartbeat(
    job_id: uuid.UUID, body: LeaseBody, kind: WorkerStage, uow: UowDep, request: Request
) -> LeaseState:
    seconds = _keeping(
        uow,
        lambda: service.heartbeat(
            uow.db, kind, job_id, body.lease_token, settings=_settings(request), now=utcnow()
        ),
    )
    uow.commit()
    return LeaseState(lease_seconds=seconds)


@internal_router.post("/{job_id}/progress", status_code=204)
def progress(job_id: uuid.UUID, body: ProgressBody, kind: WorkerStage, uow: UowDep) -> Response:
    _keeping(
        uow,
        lambda: service.progress(uow.db, kind, job_id, body.lease_token, body.status, utcnow()),
    )
    uow.commit()
    return Response(status_code=204)


@internal_router.put("/{job_id}/artifacts/{name}", status_code=204)
async def upload_artifact(
    job_id: uuid.UUID,
    name: ArtifactName,
    kind: WorkerStage,
    lease_token: LeaseToken,
    uow: UowDep,
    store: StoreDep,
    request: Request,
) -> Response:
    settings = _settings(request)
    limit = settings.job_artifact_max_bytes
    incoming = settings.storage_dir / ".incoming"
    incoming.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, tmp = tempfile.mkstemp(dir=incoming, prefix="art-")
    path = Path(tmp)
    try:
        received = 0
        with os.fdopen(fd, "wb") as fh:
            async for chunk in request.stream():
                received += len(chunk)
                if received > limit:
                    raise AppError(413, "ARTIFACT_TOO_LARGE", "The artifact is too large.")
                fh.write(chunk)
        problem = await run_in_threadpool(check_artifact, name, path)
        if problem is not None:
            raise AppError(422, "ARTIFACT_INVALID", problem)

        def store_it() -> None:
            _keeping(
                uow,
                lambda: service.store_artifact(
                    uow.db, store, kind, job_id, lease_token, name, path, utcnow()
                ),
            )
            uow.commit()

        await run_in_threadpool(store_it)
    finally:
        path.unlink(missing_ok=True)
    return Response(status_code=204)


@internal_router.post("/{job_id}/complete", status_code=204)
def complete(
    job_id: uuid.UUID,
    body: CompleteBody,
    kind: WorkerStage,
    uow: UowDep,
    dispatcher: DispatcherDep,
    request: Request,
) -> Response:
    out = service.Outbox()
    _keeping(
        uow,
        lambda: service.complete(
            uow.db, kind, job_id, body, settings=_settings(request), now=utcnow(), out=out
        ),
    )
    _commit_and_send(uow, out, dispatcher)
    return Response(status_code=204)


@internal_router.post("/{job_id}/fail", status_code=204)
def fail(
    job_id: uuid.UUID, body: FailBody, kind: WorkerStage, uow: UowDep, request: Request
) -> Response:
    _keeping(
        uow,
        lambda: service.fail(
            uow.db,
            kind,
            job_id,
            body,
            settings=_settings(request),
            now=utcnow(),
        ),
    )
    uow.commit()
    return Response(status_code=204)


# =========================================================================== admins


@admin_router.get("/dead-letter", response_model=JobListOut)
def dead_letter(_: PlatformAdmin, uow: UowDep) -> JobListOut:
    return JobListOut(items=[_job_out(j) for j in service.dead_letters(uow.db)])


@admin_router.post("/{job_id}/retry", response_model=JobOut)
def admin_retry(
    job_id: uuid.UUID, admin: PlatformAdmin, uow: UowDep, dispatcher: DispatcherDep
) -> JobOut:
    out = service.Outbox()
    job = service.admin_retry(uow, admin.user_id, job_id, utcnow(), out)
    _commit_and_send(uow, out, dispatcher)
    return _job_out(job, service.events(uow.db, job.id))
