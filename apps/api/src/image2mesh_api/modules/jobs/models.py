"""Generation jobs: the durable state machine (PRD §11, ADR-0004).

PostgreSQL is the only record of a job. Redis carries dispatch messages that can be lost or
duplicated; the sweeper re-dispatches from here and the lease columns make duplicates
harmless. Every status change appends a ``job_events`` row (append-only, enforced by a
trigger), so the history shown to users is the persisted history.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from image2mesh_api.db import Base

JOB_STATUSES = (
    "CREATED",
    "INPUT_VALIDATION",
    "QUEUED",
    "INFERENCE_RUNNING",
    "GEOMETRY_PROCESSING",
    "QUALITY_CHECK",
    "EXPORTING",
    "SUCCEEDED",
    "FAILED",
    "CANCELLED",
    "EXPIRED",
)
TERMINAL = ("SUCCEEDED", "FAILED", "CANCELLED", "EXPIRED")
WORK_STAGES = ("inference", "geometry")
_TERMINAL_SQL = "('SUCCEEDED','FAILED','CANCELLED','EXPIRED')"


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        CheckConstraint(f"status IN {JOB_STATUSES}", name="status_valid"),
        CheckConstraint(f"stage IS NULL OR stage IN {WORK_STAGES}", name="stage_valid"),
        CheckConstraint(
            f"(status IN {_TERMINAL_SQL}) = (finished_at IS NOT NULL)", name="finished_iff_terminal"
        ),
        CheckConstraint(
            "(lease_owner IS NULL) = (lease_token_hash IS NULL) AND "
            "(lease_owner IS NULL) = (lease_expires_at IS NULL)",
            name="lease_complete",
        ),
        CheckConstraint(
            f"lease_owner IS NULL OR status NOT IN {_TERMINAL_SQL}", name="no_lease_when_done"
        ),
        CheckConstraint(
            "stage_attempts >= 0 AND stage_attempts <= max_attempts", name="attempts_range"
        ),
        CheckConstraint("dead_lettered_at IS NULL OR status = 'FAILED'", name="dlq_only_failed"),
        UniqueConstraint("requested_by", "idempotency_key", name="uq_jobs_idempotency"),
        Index("ix_jobs_project", "project_id", text("created_at DESC")),
        Index(
            "ix_jobs_active",
            "workspace_id",
            postgresql_where=text(f"status NOT IN {_TERMINAL_SQL}"),
        ),
        Index(
            "ix_jobs_lease", "lease_expires_at", postgresql_where=text("lease_owner IS NOT NULL")
        ),
        Index(
            "ix_jobs_dead_letter",
            "dead_lettered_at",
            postgresql_where=text("dead_lettered_at IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="RESTRICT")
    )
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="RESTRICT"))
    requested_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    status: Mapped[str] = mapped_column(String(24))
    # The work stage currently queued or running (None once terminal).
    stage: Mapped[str | None] = mapped_column(String(16))
    purpose: Mapped[str] = mapped_column(String(32))
    structure: Mapped[str] = mapped_column(String(32))
    settings: Mapped[dict[str, Any]] = mapped_column(JSONB)
    # Router decision at creation (primary/fallback/reasons/warnings), stored verbatim.
    route: Mapped[dict[str, Any]] = mapped_column(JSONB)
    # Snapshot of the confirmed inputs: [{image_id, asset_id, view_role, sha256}].
    inputs: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    input_set_revision: Mapped[int] = mapped_column(Integer)
    model_id: Mapped[str] = mapped_column(String(100))
    # What really ran, reported by the inference worker (ENG-07). Null until then.
    model_version: Mapped[str | None] = mapped_column(String(100))
    # Full provenance of the inference run (PB Phase 5: revisions, checkpoint hash, licence,
    # seed, runtime, VRAM peak, input and raw-output hashes), as reported and cross-checked.
    provenance: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    is_mock: Mapped[bool] = mapped_column(Boolean)
    idempotency_key: Mapped[str] = mapped_column(String(100))
    request_hash: Mapped[str] = mapped_column(String(64))
    stage_attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    max_attempts: Mapped[int] = mapped_column(Integer)
    total_attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    retry_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    lease_owner: Mapped[str | None] = mapped_column(String(100))
    lease_token_hash: Mapped[bytes | None] = mapped_column(LargeBinary(32))
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    not_before: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    queued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # When the current lease was first taken; bounds a stage's runtime (max runtime).
    stage_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(String(500))
    error_retryable: Mapped[bool | None] = mapped_column(Boolean)
    dead_lettered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class JobEvent(Base):
    """One persisted state transition (or lease event). Append-only (trigger in migration)."""

    __tablename__ = "job_events"
    __table_args__ = (Index("ix_job_events_job", "job_id", "seq", unique=True),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id", ondelete="RESTRICT"))
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="RESTRICT")
    )
    seq: Mapped[int] = mapped_column(Integer)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    from_status: Mapped[str | None] = mapped_column(String(24))
    to_status: Mapped[str] = mapped_column(String(24))
    stage: Mapped[str | None] = mapped_column(String(16))
    attempt: Mapped[int | None] = mapped_column(Integer)
    worker_id: Mapped[str | None] = mapped_column(String(100))
    # Stable code for why it happened, e.g. LEASE_EXPIRED, USER_CANCELLED, RETRY_SCHEDULED.
    code: Mapped[str | None] = mapped_column(String(64))
    detail: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")


class QualityReportRow(Base):
    __tablename__ = "quality_reports"

    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("jobs.id", ondelete="RESTRICT"), primary_key=True
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="RESTRICT")
    )
    gate: Mapped[str] = mapped_column(String(32))
    passed: Mapped[bool] = mapped_column(Boolean)
    # The contract QualityReport, stored verbatim.
    report: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
