"""Admin API bodies for /api/v1/admin/engines."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from image2mesh_contracts import ANY_CATEGORY, Purpose, Structure, SubjectCategory

Eligibility = Literal["approved", "pending_legal", "blocked", "not_applicable"]
Capability = Literal["verified", "experimental", "unsupported"]


def allowed_categories() -> set[str]:
    """``any`` plus every real subject class. UNKNOWN is a result, never a capability."""
    return {ANY_CATEGORY} | {c.value for c in SubjectCategory if c is not SubjectCategory.UNKNOWN}


class EngineOut(BaseModel):
    model_id: str
    version: str
    adapter: str
    implemented: bool
    is_mock: bool
    in_catalog: bool
    input_modes: list[str]
    max_views: int
    accepted_view_roles: list[str]
    output_types: list[str]
    license_id: str
    enabled: bool
    commercial_eligibility: Eligibility
    capability_status: Capability
    purposes: list[Purpose]
    structures: list[Structure]
    categories: list[str]
    min_vram_gb: float
    est_runtime_seconds: tuple[int, int] | None = Field(
        description="Measured (min, max) wall time, or null when not measured"
    )
    min_input_short_side_px: int | None
    benchmark_version: str | None
    benchmark_scores: dict[Purpose, float]
    known_limitations: list[str]
    revision: int
    updated_at: datetime


class EngineUpdate(BaseModel):
    """Admin-owned fields only. Input modes, max views, view roles, outputs and the licence id
    are facts about the adapter's code and change only with the engine catalogue."""

    model_config = ConfigDict(extra="forbid")

    revision: int = Field(ge=1, description="The revision you read; stale edits are refused")
    enabled: bool | None = None
    commercial_eligibility: Eligibility | None = None
    capability_status: Capability | None = None
    purposes: list[Purpose] | None = Field(default=None, max_length=len(Purpose))
    structures: list[Structure] | None = Field(default=None, max_length=len(Structure))
    categories: list[str] | None = Field(default=None, min_length=1, max_length=32)
    min_vram_gb: float | None = Field(default=None, ge=0, le=1024)
    est_runtime_seconds: tuple[int, int] | None = None
    clear_est_runtime: bool = False
    min_input_short_side_px: int | None = Field(default=None, ge=1, le=16384)
    clear_min_input_short_side: bool = False
    benchmark_version: str | None = Field(default=None, min_length=1, max_length=100)
    benchmark_scores: dict[Purpose, float] | None = None
    known_limitations: list[str] | None = Field(default=None, max_length=20)

    @field_validator("purposes", "structures")
    @classmethod
    def _unique(cls, v: list[str] | None) -> list[str] | None:
        if v is not None and len(set(v)) != len(v):
            raise ValueError("must not repeat")
        return v

    @field_validator("categories")
    @classmethod
    def _categories(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return v
        if len(set(v)) != len(v):
            raise ValueError("must not repeat")
        unknown = sorted(set(v) - allowed_categories())
        if unknown:
            raise ValueError(f"unknown categories: {unknown}")
        return v

    @field_validator("est_runtime_seconds")
    @classmethod
    def _runtime(cls, v: tuple[int, int] | None) -> tuple[int, int] | None:
        if v is not None and not (0 < v[0] <= v[1] <= 86_400):
            raise ValueError("must be (min, max) seconds with 0 < min <= max <= 86400")
        return v

    @field_validator("benchmark_scores")
    @classmethod
    def _scores(cls, v: dict[Purpose, float] | None) -> dict[Purpose, float] | None:
        if v is not None and any(not 0 <= s <= 1 for s in v.values()):
            raise ValueError("scores must be between 0 and 1")
        return v

    @field_validator("known_limitations")
    @classmethod
    def _limitations(cls, v: list[str] | None) -> list[str] | None:
        if v is not None and any(not 0 < len(item.strip()) <= 300 for item in v):
            raise ValueError("each limitation must be 1-300 characters")
        return v

    @model_validator(mode="after")
    def _consistent(self) -> EngineUpdate:
        if self.clear_est_runtime and self.est_runtime_seconds is not None:
            raise ValueError("set est_runtime_seconds or clear_est_runtime, not both")
        if self.clear_min_input_short_side and self.min_input_short_side_px is not None:
            raise ValueError("set min_input_short_side_px or clear it, not both")
        return self
