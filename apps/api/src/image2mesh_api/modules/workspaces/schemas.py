"""Request and response bodies for /api/v1/workspaces and /api/v1/invitations."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from image2mesh_api.modules.identity.schemas import MAX_EMAIL_LENGTH, normalize_email
from image2mesh_api.modules.workspaces.roles import Role


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _clean_name(value: str) -> str:
    cleaned = " ".join(value.split())
    if not cleaned:
        raise ValueError("must not be blank")
    return cleaned


class WorkspaceCreate(_Strict):
    name: str = Field(min_length=1, max_length=80)

    _name = field_validator("name")(_clean_name)


class WorkspaceUpdate(_Strict):
    name: str = Field(min_length=1, max_length=80)

    _name = field_validator("name")(_clean_name)


class WorkspaceOut(BaseModel):
    id: uuid.UUID
    name: str
    role: Role
    created_at: datetime


class MemberOut(BaseModel):
    user_id: uuid.UUID
    email: str
    role: Role
    joined_at: datetime


class MemberRoleUpdate(_Strict):
    role: Literal[Role.ADMIN, Role.MEMBER]


class InvitationCreate(_Strict):
    email: str = Field(max_length=MAX_EMAIL_LENGTH + 20)
    role: Literal[Role.ADMIN, Role.MEMBER] = Role.MEMBER

    @field_validator("email")
    @classmethod
    def _normalize(cls, v: str) -> str:
        return normalize_email(v)


class InvitationOut(BaseModel):
    id: uuid.UUID
    email: str
    role: Role
    created_at: datetime
    expires_at: datetime


class InvitationAccept(_Strict):
    token: str = Field(min_length=1, max_length=128)
