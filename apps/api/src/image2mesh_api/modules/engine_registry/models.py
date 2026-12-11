"""The engine registry table (ADR-0005, PB Phase 4).

One row per reconstruction engine. Code-owned columns are copied from the shared catalogue
(``image2mesh_contracts.engines``) by ``service.sync_catalog``; admin-owned columns are edited
through the audited admin API. The CHECK constraints repeat the most important rules in the
database, so no code path (or manual SQL) can enable an engine that is unapproved, unverified,
unbenchmarked or a mock claiming commercial approval.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, CheckConstraint, DateTime, Float, ForeignKey, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from image2mesh_api.db import Base

COMMERCIAL_ELIGIBILITY = ("approved", "pending_legal", "blocked", "not_applicable")
CAPABILITY_STATUSES = ("verified", "experimental", "unsupported")


class Engine(Base):
    __tablename__ = "engines"
    __table_args__ = (
        CheckConstraint(
            f"commercial_eligibility IN {COMMERCIAL_ELIGIBILITY}", name="eligibility_valid"
        ),
        CheckConstraint(f"capability_status IN {CAPABILITY_STATUSES}", name="capability_valid"),
        CheckConstraint("is_mock = (left(model_id, 5) = 'mock-')", name="mock_prefix"),
        CheckConstraint(
            "is_mock = (commercial_eligibility = 'not_applicable')", name="mock_never_commercial"
        ),
        CheckConstraint("max_views BETWEEN 1 AND 6", name="max_views_range"),
        CheckConstraint("min_vram_gb >= 0", name="vram_non_negative"),
        CheckConstraint(
            "est_runtime_min_s IS NULL OR (est_runtime_min_s > 0 AND est_runtime_max_s "
            ">= est_runtime_min_s)",
            name="runtime_range",
        ),
        CheckConstraint(
            "(est_runtime_min_s IS NULL) = (est_runtime_max_s IS NULL)", name="runtime_pair"
        ),
        # Onboarding checklist (AI_ENGINE_REGISTRY.md): an engine can be enabled only while it
        # is in the catalogue and has a verified capability; a real engine also needs legal
        # approval and a recorded benchmark.
        CheckConstraint(
            "NOT enabled OR (in_catalog AND implemented AND capability_status = 'verified' AND "
            "(is_mock OR (commercial_eligibility = 'approved' AND benchmark_version IS NOT NULL)))",
            name="enabled_requirements",
        ),
    )

    model_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    # --- code-owned (from the catalogue) ---
    version: Mapped[str] = mapped_column(String(100))
    adapter: Mapped[str] = mapped_column(String(64))
    implemented: Mapped[bool] = mapped_column(Boolean)
    is_mock: Mapped[bool] = mapped_column(Boolean)
    input_modes: Mapped[list[str]] = mapped_column(JSONB)
    max_views: Mapped[int] = mapped_column(Integer)
    accepted_view_roles: Mapped[list[str]] = mapped_column(JSONB)
    output_types: Mapped[list[str]] = mapped_column(JSONB)
    license_id: Mapped[str] = mapped_column(String(100))
    in_catalog: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    # --- admin-owned ---
    enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    commercial_eligibility: Mapped[str] = mapped_column(String(16))
    capability_status: Mapped[str] = mapped_column(String(16))
    purposes: Mapped[list[str]] = mapped_column(JSONB)
    structures: Mapped[list[str]] = mapped_column(JSONB)
    categories: Mapped[list[str]] = mapped_column(JSONB)
    min_vram_gb: Mapped[float] = mapped_column(Float)
    est_runtime_min_s: Mapped[int | None] = mapped_column(Integer)
    est_runtime_max_s: Mapped[int | None] = mapped_column(Integer)
    min_input_short_side_px: Mapped[int | None] = mapped_column(Integer)
    benchmark_version: Mapped[str | None] = mapped_column(String(100))
    # {purpose: score in [0, 1]} from the benchmark named by benchmark_version. Never estimated.
    benchmark_scores: Mapped[dict[str, Any]] = mapped_column(
        JSONB, default=dict, server_default="{}"
    )
    known_limitations: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default="[]")
    # Optimistic concurrency for admin edits.
    revision: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
