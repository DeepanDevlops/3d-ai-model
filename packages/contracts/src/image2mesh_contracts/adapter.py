"""Model adapter metadata contract (ADR-0005).

The control-plane engine registry stores and routes on these declarations, so they
must describe what the adapter really does, not what the model's marketing claims.
"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, model_validator


class InputMode(str, Enum):
    SINGLE_IMAGE = "single_image"
    MULTI_VIEW = "multi_view"


class CapabilityStatus(str, Enum):
    VERIFIED = "verified"
    EXPERIMENTAL = "experimental"
    UNSUPPORTED = "unsupported"


class CommercialEligibility(str, Enum):
    APPROVED = "approved"
    PENDING_LEGAL = "pending_legal"
    BLOCKED = "blocked"
    NOT_APPLICABLE = "not_applicable"  # mocks: never used for customers


class AdapterMetadata(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    model_id: str = Field(min_length=1, max_length=100)
    version: str = Field(min_length=1)
    is_mock: bool
    input_modes: tuple[InputMode, ...] = Field(min_length=1)
    max_views: int = Field(ge=1, le=6)
    capability_status: CapabilityStatus
    license_id: str = Field(min_length=1)
    commercial_eligibility: CommercialEligibility
    min_vram_gb: float = Field(ge=0)
    output_types: tuple[str, ...] = Field(min_length=1)
    known_limitations: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _check_consistency(self) -> AdapterMetadata:
        if self.is_mock != self.model_id.startswith("mock-"):
            msg = "mock adapters must use a 'mock-' model_id prefix, and only mocks may use it"
            raise ValueError(msg)
        if self.is_mock and self.commercial_eligibility is not CommercialEligibility.NOT_APPLICABLE:
            msg = "mock adapters must declare commercial_eligibility=not_applicable"
            raise ValueError(msg)
        if InputMode.MULTI_VIEW not in self.input_modes and self.max_views != 1:
            msg = "an adapter without multi_view input must declare max_views=1"
            raise ValueError(msg)
        return self
