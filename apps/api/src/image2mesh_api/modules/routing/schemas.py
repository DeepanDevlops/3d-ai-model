"""Bodies for /api/v1/routing/profiles and /api/v1/projects/{id}/routing/preview."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from image2mesh_contracts import Purpose, Structure

Availability = Literal["verified", "experimental", "planned"]


class PurposeOut(BaseModel):
    purpose: Purpose
    label: str
    description: str
    availability: Availability
    structures: list[Structure]
    note: str


class StructureOut(BaseModel):
    structure: Structure
    label: str
    description: str
    availability: Availability
    note: str


class ProfilesOut(BaseModel):
    purposes: list[PurposeOut]
    structures: list[StructureOut]


class RoutePreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    purpose: Purpose
    structure: Structure
    preferred_model_id: str | None = Field(default=None, min_length=1, max_length=100)


class ReasonOut(BaseModel):
    code: str
    message: str


class RankedOut(BaseModel):
    model_id: str
    benchmark_score: float | None = Field(description="Measured score; null when not measured")
    benchmark_version: str | None
    queue_age_seconds: float | None = Field(description="Null until the job queue exists")
    est_runtime_max_seconds: int | None
    is_mock: bool


class ExclusionOut(BaseModel):
    model_id: str
    reasons: list[ReasonOut]


class RouteDecisionOut(BaseModel):
    outcome: Literal["ROUTED", "NEED_MORE_INPUT", "UNSUPPORTED", "UNAVAILABLE"]
    preview: Literal[True] = Field(
        default=True, description="A preview only: nothing is queued or reserved"
    )
    purpose: Purpose
    structure: Structure
    primary: str | None
    fallback: str | None
    reasons: list[ReasonOut]
    warnings: list[ReasonOut]
    ranked: list[RankedOut]
    excluded: list[ExclusionOut]
    hidden_exclusions: int = Field(
        description="Engines left out of 'excluded' because they are not offered to customers "
        "(disabled, unapproved, unverified...). Platform admins see them all."
    )
