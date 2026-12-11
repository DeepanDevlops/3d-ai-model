"""Job service (PRD §11, ADR-0004, D-49..D-53).

User side: create (idempotent, routed, inputs snapshotted), read, list, cancel, retry,
result. Worker side (internal API, no database credentials on workers): claim a lease,
heartbeat, report progress, upload artifacts, complete or fail. ``sweeper.py`` recovers
expired leases and lost dispatches.

Rules that hold everywhere:
- every status change goes through ``_move`` (checked against ``state.ALLOWED`` and appended
  to ``job_events`` in the same transaction);
- a worker call is accepted only with the current, unexpired lease token, so a worker that
  was presumed dead can never overwrite a newer attempt;
- functions return the dispatch messages to send; callers send them only after commit.
"""

from __future__ import annotations

import hashlib
import json
import random
import secrets
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, TypeAlias

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from image2mesh_api.config import Settings
from image2mesh_api.db import UnitOfWork
from image2mesh_api.errors import AppError, not_found
from image2mesh_api.modules.assets import service as assets
from image2mesh_api.modules.audit import service as audit
from image2mesh_api.modules.identity.service import Authenticated
from image2mesh_api.modules.input_qa import service as inputs
from image2mesh_api.modules.jobs import state
from image2mesh_api.modules.jobs.models import Job, JobEvent, QualityReportRow
from image2mesh_api.modules.projects import service as projects
from image2mesh_api.modules.routing import service as routing
from image2mesh_api.modules.routing.service import Decision, Outcome
from image2mesh_api.modules.workspaces.roles import Action
from image2mesh_api.storage import ObjectStore, Signer
from image2mesh_contracts import (
    Claim,
    ClaimRequest,
    CompleteBody,
    FailBody,
    InputRef,
    JobDispatch,
    JobStatus,
    PrintSettings,
    Purpose,
    QualityReport,
    Structure,
    WorkerHeartbeat,
    WorkStage,
    queue_name,
)

S = JobStatus
JobRecord: TypeAlias = Job
EventRecord: TypeAlias = JobEvent
ReportRecord: TypeAlias = QualityReportRow


@dataclass(frozen=True)
class Dispatch:
    queue: str
    message: JobDispatch


@dataclass
class Outbox:
    dispatches: list[Dispatch] = field(default_factory=list)


def _status(job: Job) -> JobStatus:
    return JobStatus(job.status)


def _stage(job: Job) -> WorkStage:
    if job.stage is None:
        raise RuntimeError("job has no work stage")
    return WorkStage(job.stage)


def _dispatch(job: Job, now: datetime, out: Outbox) -> None:
    stage = _stage(job)
    model = job.model_id if stage is WorkStage.INFERENCE else None
    job.dispatched_at = now
    out.dispatches.append(
        Dispatch(queue_name(stage, model), JobDispatch(job_id=str(job.id), stage=stage))
    )


def _move(
    db: Session,
    job: Job,
    target: JobStatus,
    now: datetime,
    *,
    code: str | None = None,
    worker_id: str | None = None,
    detail: dict[str, Any] | None = None,
) -> None:
    current = JobStatus(job.status)
    state.check(current, target)
    # Make the row consistent first: _record's sequence query may autoflush it.
    job.status = target.value
    if target in state.TERMINAL:
        job.finished_at = now
        _release(job)
    _record(db, job, current, target, now, code=code, worker_id=worker_id, detail=detail)
    db.flush()


def _record(
    db: Session,
    job: Job,
    current: JobStatus | None,
    target: JobStatus,
    now: datetime,
    *,
    code: str | None = None,
    worker_id: str | None = None,
    detail: dict[str, Any] | None = None,
) -> None:
    seq = db.execute(select(func.max(JobEvent.seq)).where(JobEvent.job_id == job.id)).scalar() or 0
    db.add(
        JobEvent(
            job_id=job.id,
            workspace_id=job.workspace_id,
            seq=seq + 1,
            at=now,
            from_status=current.value if current else None,
            to_status=target.value,
            stage=job.stage,
            attempt=job.stage_attempts or None,
            worker_id=worker_id,
            code=code,
            detail=detail or {},
        )
    )


def _release(job: Job) -> None:
    job.stage_started_at = None
    job.lease_owner = None
    job.lease_token_hash = None
    job.lease_expires_at = None


def _backoff(settings: Settings, attempt: int) -> float:
    base = settings.job_retry_base_seconds * (2 ** max(0, attempt - 1))
    capped = min(settings.job_retry_max_seconds, base)
    # Full +-20 % jitter so retries of many jobs do not arrive in lockstep.
    return float(capped * random.uniform(0.8, 1.2))  # noqa: S311 - scheduling jitter, not security


def attempt_failed(
    db: Session,
    job: Job,
    settings: Settings,
    now: datetime,
    *,
    code: str,
    message: str,
    retryable: bool,
    worker_id: str | None = None,
) -> None:
    """One attempt of the current stage failed: retry later, or fail the job (DLQ when the
    failure was transient but attempts ran out)."""
    _release(job)
    if retryable and job.stage_attempts < job.max_attempts:
        delay = _backoff(settings, job.stage_attempts)
        job.not_before = now + timedelta(seconds=delay)
        job.dispatched_at = None
        _move(
            db,
            job,
            state.STAGE_ENTRY[_stage(job)],
            now,
            code="RETRY_SCHEDULED",
            worker_id=worker_id,
            detail={"failure": code, "retry_in_seconds": round(delay, 1)},
        )
        return
    job.error_code = code
    job.error_message = message
    job.error_retryable = retryable
    if retryable:
        job.dead_lettered_at = now
    _move(
        db,
        job,
        S.FAILED,
        now,
        code="DEAD_LETTERED" if retryable else code,
        worker_id=worker_id,
        detail={"failure": code, "attempts": job.stage_attempts},
    )


# =========================================================================== user side


def _request_hash(project_id: uuid.UUID, body: dict[str, Any]) -> str:
    canonical = json.dumps({"project": str(project_id), **body}, sort_keys=True)
    return hashlib.sha256(canonical.encode()).hexdigest()


@dataclass(frozen=True)
class CreateRequest:
    purpose: Purpose
    structure: Structure
    preferred_model_id: str | None
    settings: PrintSettings
    idempotency_key: str

    def canonical(self) -> dict[str, Any]:
        return {
            "purpose": self.purpose.value,
            "structure": self.structure.value,
            "preferred_model_id": self.preferred_model_id,
            "settings": self.settings.model_dump(mode="json"),
        }


def _by_idempotency(db: Session, user_id: uuid.UUID, key: str) -> Job | None:
    return db.execute(
        select(Job).where(Job.requested_by == user_id, Job.idempotency_key == key)
    ).scalar_one_or_none()


def _idempotent_reply(job: Job, request_hash: str) -> Job:
    if job.request_hash != request_hash:
        raise AppError(
            409,
            "IDEMPOTENCY_KEY_REUSED",
            "This Idempotency-Key was already used for a different request.",
        )
    return job


def _route_error(decision: Decision) -> AppError:
    codes = ", ".join(r.code for r in decision.reasons)
    text = " ".join(r.message for r in decision.reasons)
    return AppError(
        409,
        "ROUTE_NOT_AVAILABLE",
        f"No engine can take this job ({decision.outcome.value}: {codes}). {text}",
    )


def create(
    uow: UnitOfWork,
    auth: Authenticated,
    project_id: uuid.UUID,
    req: CreateRequest,
    *,
    settings: Settings,
    heartbeats: list[WorkerHeartbeat] | None,
    now: datetime,
    out: Outbox,
) -> tuple[Job, bool]:
    """Returns (job, created). A repeated request with the same key returns the first job."""
    db = uow.db
    idempotency_key = req.idempotency_key
    project = projects.require_project(db, auth, project_id, Action.EDIT_PROJECT)
    request_hash = _request_hash(project.id, req.canonical())
    existing = _by_idempotency(db, auth.user_id, idempotency_key)
    if existing is not None:
        return _idempotent_reply(existing, request_hash), False

    active = db.execute(
        select(func.count())
        .select_from(Job)
        .where(Job.workspace_id == project.workspace_id, Job.status.not_in(state_terminal()))
    ).scalar_one()
    if active >= settings.jobs_max_active_per_workspace:
        raise AppError(
            409,
            "TOO_MANY_ACTIVE_JOBS",
            f"This workspace already has {active} jobs in progress. Wait for one to finish.",
        )

    decision = routing.preview(
        db,
        auth,
        project.id,
        purpose=req.purpose,
        structure=req.structure,
        preferred_model_id=req.preferred_model_id,
        heartbeats=heartbeats,
        production=settings.app_env == "production",
    )
    if decision.outcome is not Outcome.ROUTED or decision.primary is None:
        raise _route_error(decision)
    snapshot = inputs.summary(db, auth, project.id)
    if snapshot.input_set is None or snapshot.input_set.status != "confirmed":
        raise AppError(409, "INPUTS_NOT_CONFIRMED", "Confirm the input images first.")
    images = []
    for image in snapshot.images:
        normalized = assets.get_stored(db, image.normalized_asset_id)
        images.append(
            {
                "image_id": str(image.id),
                "asset_id": str(normalized.id),
                "view_role": image.view_role,
                "sha256": normalized.sha256,
            }
        )
    primary = next(r for r in decision.ranked if r.model_id == decision.primary)

    job = Job(
        workspace_id=project.workspace_id,
        project_id=project.id,
        requested_by=auth.user_id,
        status=S.CREATED.value,
        stage=WorkStage.INFERENCE.value,
        purpose=req.purpose.value,
        structure=req.structure.value,
        settings=req.settings.model_dump(mode="json"),
        route=routing.decision_json(decision),
        inputs=images,
        input_set_revision=snapshot.input_set.revision,
        model_id=decision.primary,
        is_mock=primary.is_mock,
        idempotency_key=idempotency_key,
        request_hash=request_hash,
        max_attempts=settings.job_max_attempts,
        queued_at=now,
    )
    db.add(job)
    try:
        db.flush()
    except IntegrityError:
        # A concurrent request with the same key won the race: answer with its job.
        db.rollback()
        winner = _by_idempotency(db, auth.user_id, idempotency_key)
        if winner is None:
            raise
        return _idempotent_reply(winner, request_hash), False
    _record(db, job, None, S.CREATED, now, code="REQUESTED")
    _move(db, job, S.INPUT_VALIDATION, now)
    _move(db, job, S.QUEUED, now, detail={"model_id": job.model_id})
    _dispatch(job, now, out)
    audit.record(
        db,
        "job.created",
        actor_user_id=auth.user_id,
        workspace_id=job.workspace_id,
        target_type="job",
        target_id=job.id,
        request_id=uow.request_id,
        details={"project_id": str(project.id), "model_id": job.model_id, "is_mock": job.is_mock},
    )
    db.flush()
    db.refresh(job)
    return job, True


def state_terminal() -> list[str]:
    return [s.value for s in state.TERMINAL]


def _load_for(db: Session, auth: Authenticated, job_id: uuid.UUID, action: Action) -> Job:
    job = db.execute(select(Job).where(Job.id == job_id).with_for_update()).scalar_one_or_none()
    if job is None:
        raise not_found()
    # 404 for other tenants and for jobs of deleted projects (the project check does both).
    projects.require_project(db, auth, job.project_id, action)
    return job


def get(db: Session, auth: Authenticated, job_id: uuid.UUID) -> Job:
    return _load_for(db, auth, job_id, Action.VIEW_WORKSPACE)


def events(db: Session, job_id: uuid.UUID) -> list[JobEvent]:
    return list(
        db.execute(
            select(JobEvent).where(JobEvent.job_id == job_id).order_by(JobEvent.seq)
        ).scalars()
    )


def list_for_project(db: Session, auth: Authenticated, project_id: uuid.UUID) -> list[Job]:
    project = projects.require_project(db, auth, project_id, Action.VIEW_WORKSPACE)
    return list(
        db.execute(
            select(Job)
            .where(Job.project_id == project.id)
            .order_by(Job.created_at.desc())
            .limit(50)
        ).scalars()
    )


def cancel(uow: UnitOfWork, auth: Authenticated, job_id: uuid.UUID, now: datetime) -> Job:
    job = _load_for(uow.db, auth, job_id, Action.EDIT_PROJECT)
    if _status(job) in state.TERMINAL:
        raise AppError(409, "JOB_FINISHED", "This job has already finished.")
    _move(uow.db, job, S.CANCELLED, now, code="USER_CANCELLED")
    audit.record(
        uow.db,
        "job.cancelled",
        actor_user_id=auth.user_id,
        workspace_id=job.workspace_id,
        target_type="job",
        target_id=job.id,
        request_id=uow.request_id,
    )
    return job


def _retry(
    uow: UnitOfWork, job: Job, actor: uuid.UUID, now: datetime, out: Outbox, *, via: str
) -> Job:
    if _status(job) is not S.FAILED:
        raise AppError(409, "JOB_NOT_RETRYABLE", "Only failed jobs can be retried.")
    if job.error_code in state.NOT_RETRYABLE_BY_USER:
        raise AppError(
            409,
            "JOB_NOT_RETRYABLE",
            "Retrying would give the same result. "
            "Change the inputs or settings and start a new job.",
        )
    previous = job.error_code
    job.error_code = job.error_message = None
    job.error_retryable = None
    job.dead_lettered_at = None
    job.finished_at = None
    job.stage_attempts = 0
    job.not_before = None
    job.retry_count += 1
    job.queued_at = now
    _move(uow.db, job, state.STAGE_ENTRY[_stage(job)], now, code="RETRIED", detail={"via": via})
    _dispatch(job, now, out)
    audit.record(
        uow.db,
        "job.retried",
        actor_user_id=actor,
        workspace_id=job.workspace_id,
        target_type="job",
        target_id=job.id,
        request_id=uow.request_id,
        details={"via": via, "previous_error": previous},
    )
    return job


def retry(
    uow: UnitOfWork, auth: Authenticated, job_id: uuid.UUID, now: datetime, out: Outbox
) -> Job:
    job = _load_for(uow.db, auth, job_id, Action.EDIT_PROJECT)
    return _retry(uow, job, auth.user_id, now, out, via="user")


def admin_retry(
    uow: UnitOfWork, admin_id: uuid.UUID, job_id: uuid.UUID, now: datetime, out: Outbox
) -> Job:
    job = uow.db.execute(select(Job).where(Job.id == job_id).with_for_update()).scalar_one_or_none()
    if job is None:
        raise not_found()
    if job.dead_lettered_at is None:
        raise AppError(409, "JOB_NOT_DEAD_LETTERED", "Only dead-lettered jobs are retried here.")
    return _retry(uow, job, admin_id, now, out, via="admin")


def dead_letters(db: Session, limit: int = 100) -> list[Job]:
    return list(
        db.execute(
            select(Job)
            .where(Job.dead_lettered_at.is_not(None))
            .order_by(Job.dead_lettered_at.desc())
            .limit(limit)
        ).scalars()
    )


def report(db: Session, job_id: uuid.UUID) -> QualityReportRow | None:
    return db.get(QualityReportRow, job_id)


def artifact(db: Session, job_id: uuid.UUID, kind: str) -> assets.AssetRecord | None:
    return assets.job_artifact(db, job_id, kind)


# =========================================================================== worker side


def _hash(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def _locked(db: Session, job_id: uuid.UUID) -> Job:
    job = db.execute(select(Job).where(Job.id == job_id).with_for_update()).scalar_one_or_none()
    if job is None:
        raise AppError(404, "JOB_NOT_FOUND", "No such job.")
    return job


class KeepChangesError(AppError):
    """An error answer whose state changes (e.g. job cancelled, attempt failed) must still be
    committed. The internal router commits before returning it."""


def _not_active() -> AppError:
    return KeepChangesError(409, "JOB_NOT_ACTIVE", "This job is no longer active; drop the work.")


def _project_gone(db: Session, job: Job, now: datetime) -> bool:
    if projects.is_deleted(db, job.project_id) and _status(job) not in state.TERMINAL:
        _move(db, job, S.CANCELLED, now, code="PROJECT_DELETED")
        return True
    return False


def _claim_sources(
    db: Session, job: Job, kind: WorkStage, *, settings: Settings, signer: Signer, now: datetime
) -> tuple[list[InputRef], str | None]:
    """Signed links to what the stage reads: input images, or the raw mesh."""
    ttl = settings.download_url_ttl_seconds
    refs: list[InputRef] = []
    raw_url: str | None = None
    if kind is WorkStage.INFERENCE:
        for image in job.inputs:
            try:
                asset = assets.get_stored(db, uuid.UUID(image["asset_id"]))
            except AppError:
                attempt_failed(
                    db,
                    job,
                    settings,
                    now,
                    code="INPUT_GONE",
                    retryable=False,
                    message="An input image was removed after the job was created.",
                )
                raise _not_active() from None
            refs.append(
                InputRef(
                    view_role=image["view_role"],
                    sha256=image["sha256"],
                    url=assets.signed_content_path(signer, asset.id, ttl),
                )
            )
    else:
        raw = assets.job_artifact(db, job.id, "raw_mesh")
        if raw is None:
            attempt_failed(
                db,
                job,
                settings,
                now,
                code="RAW_MESH_MISSING",
                retryable=False,
                message="The raw model output is missing.",
            )
            raise _not_active()
        raw_url = assets.signed_content_path(signer, raw.id, ttl)
    return refs, raw_url


def claim(
    db: Session,
    kind: WorkStage,
    job_id: uuid.UUID,
    body: ClaimRequest,
    *,
    settings: Settings,
    signer: Signer,
    now: datetime,
) -> Claim:
    job = _locked(db, job_id)
    if _project_gone(db, job, now) or _status(job) in state.TERMINAL:
        raise _not_active()
    if body.stage is not kind or job.stage != kind.value:
        raise AppError(409, "WRONG_STAGE", "The job is not waiting for this kind of worker.")
    if job.lease_owner is not None:
        if job.lease_expires_at is not None and job.lease_expires_at > now:
            raise AppError(409, "JOB_ALREADY_CLAIMED", "Another worker holds this job.")
        attempt_failed(
            db,
            job,
            settings,
            now,
            code="LEASE_EXPIRED",
            message="Worker stopped responding.",
            retryable=True,
        )
        if _status(job) in state.TERMINAL:
            raise _not_active()
    if _status(job) is not state.STAGE_ENTRY[kind]:
        raise AppError(409, "WRONG_STAGE", "The job is not waiting for a worker.")
    if job.not_before is not None and job.not_before > now:
        raise AppError(409, "JOB_NOT_DUE", "The retry for this job is not due yet.")
    if kind is WorkStage.INFERENCE and job.model_id not in body.adapters:
        raise AppError(409, "ADAPTER_NOT_SERVED", "This worker does not serve the job's engine.")

    refs, raw_url = _claim_sources(db, job, kind, settings=settings, signer=signer, now=now)

    token = secrets.token_urlsafe(32)
    job.stage_attempts += 1
    job.total_attempts += 1
    job.not_before = None
    job.lease_owner = body.worker_id
    job.lease_token_hash = _hash(token)
    job.lease_expires_at = now + timedelta(seconds=settings.job_lease_seconds)
    job.stage_started_at = now
    target = S.INFERENCE_RUNNING if kind is WorkStage.INFERENCE else S.GEOMETRY_PROCESSING
    _move(db, job, target, now, code="CLAIMED", worker_id=body.worker_id)
    return Claim(
        job_id=str(job.id),
        stage=kind,
        attempt=job.stage_attempts,
        lease_token=token,
        lease_seconds=settings.job_lease_seconds,
        model_id=job.model_id,
        settings=PrintSettings.model_validate(job.settings),
        inputs=tuple(refs),
        raw_mesh_url=raw_url,
    )


def _leased(db: Session, kind: WorkStage, job_id: uuid.UUID, token: str, now: datetime) -> Job:
    job = _locked(db, job_id)
    if _project_gone(db, job, now) or _status(job) in state.TERMINAL:
        raise _not_active()
    valid = (
        job.lease_token_hash is not None
        and secrets.compare_digest(job.lease_token_hash, _hash(token))
        and job.lease_expires_at is not None
        and job.lease_expires_at > now
        and job.stage == kind.value
    )
    if not valid:
        raise AppError(409, "LEASE_LOST", "This lease is no longer valid; drop the work.")
    return job


def heartbeat(
    db: Session,
    kind: WorkStage,
    job_id: uuid.UUID,
    token: str,
    *,
    settings: Settings,
    now: datetime,
) -> int:
    job = _leased(db, kind, job_id, token, now)
    job.lease_expires_at = now + timedelta(seconds=settings.job_lease_seconds)
    return settings.job_lease_seconds


def progress(
    db: Session, kind: WorkStage, job_id: uuid.UUID, token: str, target: JobStatus, now: datetime
) -> None:
    job = _leased(db, kind, job_id, token, now)
    if _status(job) is target:
        return  # repeated report: idempotent
    try:
        _move(db, job, target, now, worker_id=job.lease_owner)
    except state.IllegalTransitionError:
        raise AppError(409, "WRONG_STAGE", "That progress step is not valid now.") from None


ALLOWED_ARTIFACTS = {
    WorkStage.INFERENCE: {"raw_mesh"},
    WorkStage.GEOMETRY: {"print_stl", "preview_glb"},
}


def store_artifact(
    db: Session,
    store: ObjectStore,
    kind: WorkStage,
    job_id: uuid.UUID,
    token: str,
    name: str,
    source: Path,
    now: datetime,
) -> None:
    job = _leased(db, kind, job_id, token, now)
    if name not in ALLOWED_ARTIFACTS[kind]:
        raise AppError(409, "ARTIFACT_NOT_ALLOWED", "This stage cannot upload that artifact.")
    assets.store_job_artifact(
        db,
        store,
        workspace_id=job.workspace_id,
        project_id=job.project_id,
        job_id=job.id,
        kind=name,
        source=source,
    )


def complete(
    db: Session,
    kind: WorkStage,
    job_id: uuid.UUID,
    body: CompleteBody,
    *,
    settings: Settings,
    now: datetime,
    out: Outbox,
) -> None:
    job = _leased(db, kind, job_id, body.lease_token, now)
    worker = job.lease_owner
    if kind is WorkStage.INFERENCE:
        _complete_inference(db, job, body, settings, now, out, worker)
    else:
        _complete_geometry(db, job, body, settings, now, worker)


def _complete_inference(
    db: Session,
    job: Job,
    body: CompleteBody,
    settings: Settings,
    now: datetime,
    out: Outbox,
    worker: str | None,
) -> None:
    prov = body.provenance
    raw = assets.job_artifact(db, job.id, "raw_mesh")
    if prov is None or raw is None:
        raise AppError(422, "INCOMPLETE_RESULT", "Upload raw_mesh and send provenance first.")
    expected_inputs = tuple(str(i["sha256"]) for i in job.inputs)
    mismatch = (
        prov.model_id != job.model_id
        or prov.is_mock != job.is_mock
        or (prov.input_sha256 and tuple(prov.input_sha256) != expected_inputs)
        or (prov.raw_mesh_sha256 and prov.raw_mesh_sha256 != raw.sha256)
    )
    if mismatch:
        attempt_failed(
            db,
            job,
            settings,
            now,
            code="PROVENANCE_MISMATCH",
            retryable=False,
            message="The worker's report does not match the routed engine, inputs or output.",
            worker_id=worker,
        )
        return
    job.model_version = prov.model_version
    job.provenance = prov.model_dump(mode="json")
    _release(job)
    job.stage = WorkStage.GEOMETRY.value
    job.stage_attempts = 0
    job.queued_at = now
    _move(
        db,
        job,
        S.GEOMETRY_PROCESSING,
        now,
        code="INFERENCE_DONE",
        worker_id=worker,
        detail={"model_version": prov.model_version, "worker_version": prov.worker_version},
    )
    _dispatch(job, now, out)


def _save_report(db: Session, job: Job, report: QualityReport) -> None:
    row = db.get(QualityReportRow, job.id)
    data = report.model_dump(mode="json")
    if row is None:
        db.add(
            QualityReportRow(
                job_id=job.id,
                workspace_id=job.workspace_id,
                gate=report.gate,
                passed=report.passed,
                report=data,
            )
        )
    else:  # a later attempt replaces the earlier attempt's report
        row.gate, row.passed, row.report = report.gate, report.passed, data


def _complete_geometry(
    db: Session,
    job: Job,
    body: CompleteBody,
    settings: Settings,
    now: datetime,
    worker: str | None,
) -> None:
    report = body.report
    if report is None:
        raise AppError(422, "INCOMPLETE_RESULT", "Send the quality report.")
    if report.passed != (not report.failed_checks()):
        raise AppError(422, "REPORT_INCONSISTENT", "passed must match the failed checks.")
    stl = assets.job_artifact(db, job.id, "print_stl")
    if not report.passed:
        _save_report(db, job, report)
        # Never keep (or offer) an STL for a mesh that failed the strict gate.
        if stl is not None:
            assets.mark_for_purge(db, [stl.id])
        failed = ", ".join(c.code for c in report.failed_checks())
        attempt_failed(
            db,
            job,
            settings,
            now,
            code="PRINT_GATE_FAILED",
            retryable=False,
            message=f"The mesh did not pass the strict print checks: {failed}.",
            worker_id=worker,
        )
        return
    preview = assets.job_artifact(db, job.id, "preview_glb")
    if stl is None or preview is None or _status(job) is not S.EXPORTING:
        raise AppError(422, "INCOMPLETE_RESULT", "Upload print_stl and preview_glb first.")
    if report.stl_sha256 != stl.sha256 or report.stl_bytes != stl.size_bytes:
        raise AppError(422, "REPORT_INCONSISTENT", "The report does not describe the stored STL.")
    _save_report(db, job, report)
    _move(db, job, S.SUCCEEDED, now, code="COMPLETED", worker_id=worker)


def fail(
    db: Session,
    kind: WorkStage,
    job_id: uuid.UUID,
    body: FailBody,
    *,
    settings: Settings,
    now: datetime,
) -> None:
    job = _leased(db, kind, job_id, body.lease_token, now)
    attempt_failed(
        db,
        job,
        settings,
        now,
        code=body.code,
        message=body.message,
        retryable=body.retryable,
        worker_id=job.lease_owner,
    )


# =========================================================================== sweeper hooks


def cancel_for_project(db: Session, job: Job, now: datetime) -> None:
    _move(db, job, S.CANCELLED, now, code="PROJECT_DELETED")


def expire(db: Session, job: Job, now: datetime) -> None:
    job.error_code = "QUEUE_TIMEOUT"
    job.error_message = "No worker picked up the job in time."
    job.error_retryable = None
    _move(db, job, S.EXPIRED, now, code="QUEUE_TIMEOUT")


def redispatch(job: Job, now: datetime, out: Outbox) -> None:
    _dispatch(job, now, out)
