"""Request and response bodies for uploads and project inputs."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from image2mesh_contracts import ImageMetrics, Severity, SubjectAnalysis

ViewRole = Literal["front", "back", "left", "right", "top", "bottom"]
InputMode = Literal["single", "multi"]
ImageContentType = Literal["image/jpeg", "image/png", "image/webp"]


class UploadCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content_type: ImageContentType = Field(
        description="Declared type. The server identifies the real format from the bytes."
    )
    size_bytes: int = Field(gt=0)
    filename: str | None = Field(default=None, max_length=255)


class UploadTicket(BaseModel):
    upload_id: uuid.UUID
    upload_url: str = Field(description="Signed, single-use URL. PUT the raw file bytes here.")
    method: Literal["PUT"] = "PUT"
    headers: dict[str, str]
    expires_at: datetime
    max_bytes: int


class UploadComplete(BaseModel):
    model_config = ConfigDict(extra="forbid")

    view_role: ViewRole | None = None
    filename: str | None = Field(default=None, max_length=255)


class IssueOut(BaseModel):
    key: str = Field(description="Stable id; send it back in acknowledged_warnings to override")
    code: str
    severity: Severity
    overridable: bool
    message: str
    action: str
    image_ids: list[uuid.UUID]
    metric: dict[str, float | int | str | None]


class ImageLinks(BaseModel):
    thumbnail: str
    normalized: str
    original: str
    expires_in_seconds: int


class InputImageOut(BaseModel):
    id: uuid.UUID
    view_role: ViewRole | None
    original_filename: str | None
    width: int
    height: int
    metrics: ImageMetrics
    subject: SubjectAnalysis
    links: ImageLinks
    created_at: datetime


class InputSummary(BaseModel):
    project_id: uuid.UUID
    status: Literal["draft", "confirmed"]
    mode: InputMode = Field(description="Confirmed mode, or the mode implied by the image count")
    confirmed_at: datetime | None
    images: list[InputImageOut]
    issues: list[IssueOut]
    acknowledged_warnings: list[str]
    can_confirm: bool = Field(description="True when no blocking issue remains")
    enhancement: Literal["not_available"] = Field(
        default="not_available",
        description="Optional enhancement is not implemented; originals are used as uploaded.",
    )


class ViewRoleUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    view_role: ViewRole | None


class InputConfirm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: InputMode
    acknowledged_warnings: list[str] = Field(default_factory=list, max_length=64)
