"""Request and response bodies for /api/v1/projects."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def _clean_name(value: str) -> str:
    cleaned = " ".join(value.split())
    if not cleaned:
        raise ValueError("must not be blank")
    return cleaned


class ProjectCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workspace_id: uuid.UUID
    name: str = Field(min_length=1, max_length=120)

    _name = field_validator("name")(_clean_name)


class ProjectUpdate(BaseModel):
    """Rename and/or archive (status=archived) or restore (status=active)."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=120)
    status: Literal["active", "archived"] | None = None

    @field_validator("name")
    @classmethod
    def _name(cls, v: str | None) -> str | None:
        return None if v is None else _clean_name(v)

    @model_validator(mode="after")
    def _not_empty(self) -> ProjectUpdate:
        if self.name is None and self.status is None:
            raise ValueError("provide name and/or status")
        return self


class ProjectOut(BaseModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    name: str
    status: Literal["active", "archived"]
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None


class ProjectPage(BaseModel):
    items: list[ProjectOut]
    next_cursor: str | None


class DeletionScheduled(BaseModel):
    status: Literal["deletion_scheduled"] = "deletion_scheduled"
    project_id: uuid.UUID
