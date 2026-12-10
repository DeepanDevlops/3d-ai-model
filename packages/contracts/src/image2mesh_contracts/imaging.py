"""Image preflight contracts (IN-01, IN-02, IN-06, IN-08).

``ImageAnalysis`` is what the image sandbox (``image2mesh_imaging``) reports for one
uploaded file. ``QAIssue`` is the unit of feedback shown to users: every issue says what was
found, what to do about it, and whether the user may proceed anyway.

Severity rules (IN-08):
- ``blocking``: generation cannot start until the user fixes it. Never overridable.
- ``advisory``: the user may proceed after explicitly acknowledging it.
- ``info``: a fact worth knowing (e.g. orientation corrected). Needs no action.
"""

from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

ISSUE_CODE_PATTERN = r"^[A-Z][A-Z0-9_]*$"
DHASH_PATTERN = r"^[0-9a-f]{16}$"


class Severity(str, Enum):
    BLOCKING = "blocking"
    ADVISORY = "advisory"
    INFO = "info"


class QAIssue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(pattern=ISSUE_CODE_PATTERN)
    severity: Severity
    message: str = Field(min_length=1, description="What was found, in plain language")
    action: str = Field(min_length=1, description="What the user can do about it")
    metric: dict[str, float | int | str | None] = Field(default_factory=dict)

    @property
    def overridable(self) -> bool:
        return self.severity is Severity.ADVISORY


class SubjectCategory(str, Enum):
    """Kept deliberately small. UNKNOWN is returned whenever no classifier is installed."""

    UNKNOWN = "UNKNOWN"


class SubjectAnalysis(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: SubjectCategory = SubjectCategory.UNKNOWN
    confidence: float | None = Field(default=None, ge=0, le=1)
    analyzer: str = Field(description="Implementation id, e.g. 'none'")
    note: str

    @model_validator(mode="after")
    def _unknown_has_no_confidence(self) -> SubjectAnalysis:
        if self.category is SubjectCategory.UNKNOWN and self.confidence is not None:
            raise ValueError("an UNKNOWN category cannot carry a confidence")
        return self


class Fingerprint(BaseModel):
    """Compact features used for cross-view checks without re-reading pixels."""

    model_config = ConfigDict(extra="forbid")

    dhash: str = Field(pattern=DHASH_PATTERN)
    dhash_mirrored: str = Field(pattern=DHASH_PATTERN)
    hue_histogram: list[float] = Field(min_length=16, max_length=16)


class ImageMetrics(BaseModel):
    model_config = ConfigDict(extra="forbid")

    width: int = Field(gt=0, description="After orientation correction")
    height: int = Field(gt=0)
    source_format: Literal["JPEG", "PNG", "WEBP"]
    exif_orientation: int | None = Field(default=None, ge=1, le=8)
    has_alpha: bool
    transparent_fraction: float = Field(ge=0, le=1)
    sharpness: float = Field(
        ge=0, description="Laplacian variance / intensity variance of the subject area at 512 px"
    )
    mean_luminance: float = Field(ge=0, le=255)
    dark_fraction: float = Field(ge=0, le=1)
    bright_fraction: float = Field(ge=0, le=1)
    luminance_std: float = Field(ge=0)
    background: Literal["transparent", "plain", "complex"]
    subject_occupancy: float | None = Field(
        default=None, ge=0, le=1, description="None when it cannot be estimated"
    )
    subject_touches_edge: bool | None = None


class ImageAnalysis(BaseModel):
    """Sandbox result for an accepted image."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["accepted"] = "accepted"
    metrics: ImageMetrics
    fingerprint: Fingerprint
    subject: SubjectAnalysis
    issues: list[QAIssue]
    normalized_file: str = Field(description="File name inside the sandbox output directory")
    thumbnail_file: str


class ImageRejection(BaseModel):
    """Sandbox result for a file that is not a usable image. Nothing derived is kept."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["rejected"] = "rejected"
    code: str = Field(pattern=ISSUE_CODE_PATTERN)
    message: str = Field(min_length=1)
    action: str = Field(min_length=1)
