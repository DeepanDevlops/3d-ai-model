"""The job sweeper (ADR-0004): PostgreSQL is the truth, Redis only a hint.

One pass, safe to run often and from several processes (rows are locked with SKIP LOCKED):
1. cancel jobs whose project was deleted;
2. recover expired leases (the worker crashed or hung): retry with backoff, or dead-letter;
3. stop stages that ran longer than the maximum runtime;
4. expire jobs that waited in a queue too long;
5. re-dispatch waiting jobs whose dispatch is due and was not picked up.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import ColumnElement, or_, select
from sqlalchemy.orm import Session

from image2mesh_api.config import Settings
from image2mesh_api.modules.jobs import service
from image2mesh_api.modules.jobs.models import Job
from image2mesh_api.modules.projects import service as projects
from image2mesh_contracts import JobStatus

S = JobStatus
WAITING = [S.QUEUED.value, S.GEOMETRY_PROCESSING.value]
BATCH = 200


@dataclass
class SweepResult:
    cancelled: int = 0
    leases_recovered: int = 0
    timed_out: int = 0
    expired: int = 0
    redispatched: int = 0

    def as_dict(self) -> dict[str, int]:
        return dict(vars(self))


def _active(db: Session, *conditions: ColumnElement[bool]) -> list[Job]:
    stmt = (
        select(Job)
        .where(Job.status.not_in(service.state_terminal()), *conditions)
        .order_by(Job.created_at)
        .limit(BATCH)
        .with_for_update(skip_locked=True)
    )
    return list(db.execute(stmt).scalars())


def sweep(db: Session, settings: Settings, now: datetime, out: service.Outbox) -> SweepResult:
    result = SweepResult()

    active = _active(db)
    gone = projects.deleted_project_ids(db, list({j.project_id for j in active}))
    for job in active:
        if job.project_id in gone:
            service.cancel_for_project(db, job, now)
            result.cancelled += 1

    for job in _active(db, Job.lease_expires_at < now):
        service.attempt_failed(
            db,
            job,
            settings,
            now,
            code="LEASE_EXPIRED",
            retryable=True,
            message="The worker stopped responding.",
            worker_id=job.lease_owner,
        )
        result.leases_recovered += 1

    runtime = timedelta(seconds=settings.job_max_runtime_seconds)
    for job in _active(db, Job.stage_started_at < now - runtime):
        service.attempt_failed(
            db,
            job,
            settings,
            now,
            code="STAGE_TIMEOUT",
            retryable=False,
            message="The job took longer than the maximum runtime.",
            worker_id=job.lease_owner,
        )
        result.timed_out += 1

    max_age = timedelta(seconds=settings.job_queue_max_age_seconds)
    for job in _active(
        db, Job.status.in_(WAITING), Job.lease_owner.is_(None), Job.queued_at < now - max_age
    ):
        service.expire(db, job, now)
        result.expired += 1

    again = timedelta(seconds=settings.job_redispatch_after_seconds)
    for job in _active(
        db,
        Job.status.in_(WAITING),
        Job.lease_owner.is_(None),
        or_(Job.not_before.is_(None), Job.not_before <= now),
        or_(
            Job.dispatched_at.is_(None),
            Job.dispatched_at < now - again,
        ),
    ):
        service.redispatch(job, now, out)
        result.redispatched += 1
    db.flush()
    return result
