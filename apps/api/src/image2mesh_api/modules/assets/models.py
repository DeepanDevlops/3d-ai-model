"""Uploads (signed, single-use) and assets (stored objects).

An ``Upload`` is a short-lived slot the client PUTs bytes into; the bytes land in
quarantine and are only promoted to ``Asset`` rows after validation. Every asset row owns
exactly one storage key; purging deletes the object and marks the row ``purged`` (the row
stays as a tombstone for audit).
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, String, func, text
from sqlalchemy.orm import Mapped, mapped_column

from image2mesh_api.db import Base

UPLOAD_STATUSES = ("pending", "received", "completed", "rejected", "expired")
ASSET_KINDS = ("original", "normalized", "thumbnail", "raw_mesh", "print_stl", "preview_glb")
# Job outputs (Phase 4B). The raw model output is kept unchanged; derived meshes are new rows.
JOB_ASSET_KINDS = ("raw_mesh", "print_stl", "preview_glb")
ASSET_STATUSES = ("stored", "purge_pending", "purged")


class Upload(Base):
    __tablename__ = "uploads"
    __table_args__ = (
        CheckConstraint(f"status IN {UPLOAD_STATUSES}", name="status_valid"),
        CheckConstraint("declared_size > 0", name="declared_size_positive"),
        Index("ix_uploads_project_status", "project_id", "status"),
        Index(
            "ix_uploads_expiry",
            "expires_at",
            postgresql_where=text("status IN ('pending','received')"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="RESTRICT")
    )
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="RESTRICT"))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    status: Mapped[str] = mapped_column(String(16), default="pending", server_default="pending")
    declared_content_type: Mapped[str] = mapped_column(String(32))
    declared_size: Mapped[int] = mapped_column(BigInteger)
    received_size: Mapped[int | None] = mapped_column(BigInteger)
    sha256: Mapped[str | None] = mapped_column(String(64))
    quarantine_key: Mapped[str] = mapped_column(String(300))
    rejection_code: Mapped[str | None] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Asset(Base):
    __tablename__ = "assets"
    __table_args__ = (
        CheckConstraint(f"kind IN {ASSET_KINDS}", name="kind_valid"),
        CheckConstraint(f"status IN {ASSET_STATUSES}", name="status_valid"),
        CheckConstraint("status <> 'purged' OR purged_at IS NOT NULL", name="purged_at_set"),
        Index("ix_assets_project", "project_id"),
        CheckConstraint(
            f"(job_id IS NOT NULL) = (kind IN {JOB_ASSET_KINDS})", name="job_assets_have_job"
        ),
        # One output of each kind per job: a retried stage replaces nothing silently.
        Index(
            "uq_assets_job_kind",
            "job_id",
            "kind",
            unique=True,
            postgresql_where=text("job_id IS NOT NULL AND status = 'stored'"),
        ),
        Index(
            "ix_assets_purge_pending", "status", postgresql_where=text("status = 'purge_pending'")
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="RESTRICT")
    )
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="RESTRICT"))
    kind: Mapped[str] = mapped_column(String(16))
    job_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("jobs.id", ondelete="RESTRICT"))
    storage_key: Mapped[str] = mapped_column(String(300), unique=True)
    content_type: Mapped[str] = mapped_column(String(32))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), default="stored", server_default="stored")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    purged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
