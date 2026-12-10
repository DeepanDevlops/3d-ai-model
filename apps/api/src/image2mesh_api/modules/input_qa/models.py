"""Input images (one per accepted upload) and the per-project input set."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from image2mesh_api.db import Base

VIEW_ROLES = ("front", "back", "left", "right", "top", "bottom")
IMAGE_STATUSES = ("active", "removed")
INPUT_MODES = ("single", "multi")
INPUT_SET_STATUSES = ("draft", "confirmed")


class InputImage(Base):
    __tablename__ = "input_images"
    __table_args__ = (
        CheckConstraint(f"status IN {IMAGE_STATUSES}", name="status_valid"),
        CheckConstraint(f"view_role IS NULL OR view_role IN {VIEW_ROLES}", name="view_role_valid"),
        CheckConstraint("status <> 'removed' OR removed_at IS NOT NULL", name="removed_at_set"),
        # IN-03 / D-04: each view role at most once among a project's active images.
        Index(
            "uq_input_images_project_role",
            "project_id",
            "view_role",
            unique=True,
            postgresql_where=text("status = 'active' AND view_role IS NOT NULL"),
        ),
        # Exact duplicates (same bytes) are refused.
        Index(
            "uq_input_images_project_sha256",
            "project_id",
            "sha256",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
        Index("ix_input_images_project", "project_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="RESTRICT")
    )
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="RESTRICT"))
    upload_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("uploads.id", ondelete="RESTRICT"), unique=True
    )
    original_asset_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("assets.id", ondelete="RESTRICT")
    )
    normalized_asset_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("assets.id", ondelete="RESTRICT")
    )
    thumbnail_asset_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("assets.id", ondelete="RESTRICT")
    )
    original_filename: Mapped[str | None] = mapped_column(String(255))
    sha256: Mapped[str] = mapped_column(String(64))
    width: Mapped[int] = mapped_column(Integer)
    height: Mapped[int] = mapped_column(Integer)
    view_role: Mapped[str | None] = mapped_column(String(8))
    status: Mapped[str] = mapped_column(String(16), default="active", server_default="active")
    # The sandbox's ImageAnalysis (packages/contracts imaging.py), stored verbatim.
    analysis: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class InputSet(Base):
    """Confirmation state of a project's inputs. Any change to the images resets it to draft."""

    __tablename__ = "input_sets"
    __table_args__ = (
        CheckConstraint(f"status IN {INPUT_SET_STATUSES}", name="status_valid"),
        CheckConstraint(f"mode IS NULL OR mode IN {INPUT_MODES}", name="mode_valid"),
        CheckConstraint(
            "status <> 'confirmed' OR (mode IS NOT NULL AND confirmed_at IS NOT NULL)",
            name="confirmed_complete",
        ),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="RESTRICT"), primary_key=True
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="RESTRICT")
    )
    status: Mapped[str] = mapped_column(String(16), default="draft", server_default="draft")
    mode: Mapped[str | None] = mapped_column(String(8))
    revision: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    acknowledged: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default="[]")
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    confirmed_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
