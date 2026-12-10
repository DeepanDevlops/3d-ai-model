"""Request and response bodies for /api/v1/auth."""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from image2mesh_api.modules.identity.passwords import MAX_PASSWORD_LENGTH, MIN_PASSWORD_LENGTH

# Deliberately simple: one "@", no whitespace, a dot in the domain. Deliverability is proven by
# the verification email, not by parsing.
_EMAIL_SHAPE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MAX_EMAIL_LENGTH = 254


def normalize_email(value: str) -> str:
    email = value.strip().lower()
    if len(email) > MAX_EMAIL_LENGTH or not _EMAIL_SHAPE.match(email):
        raise ValueError("not a valid email address")
    return email


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)


class _HasEmail(_Strict):
    email: str = Field(max_length=MAX_EMAIL_LENGTH + 20)

    @field_validator("email")
    @classmethod
    def _normalize(cls, v: str) -> str:
        return normalize_email(v)


NewPassword = Field(min_length=MIN_PASSWORD_LENGTH, max_length=MAX_PASSWORD_LENGTH)


class RegisterRequest(_HasEmail):
    password: str = NewPassword


class LoginRequest(_HasEmail):
    # No minimum here: the policy applies when a password is set, not when it is checked.
    password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)


class EmailRequest(_HasEmail):
    pass


class TokenRequest(_Strict):
    token: str = Field(min_length=1, max_length=128)


class PasswordResetConfirm(_Strict):
    token: str = Field(min_length=1, max_length=128)
    new_password: str = NewPassword


class PasswordChange(_Strict):
    current_password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)
    new_password: str = NewPassword


class Accepted(BaseModel):
    """Same body whatever the outcome, so it never reveals whether an account exists."""

    status: Literal["accepted"] = "accepted"
    message: str


class Done(BaseModel):
    status: Literal["ok"] = "ok"


class UserOut(BaseModel):
    id: uuid.UUID
    email: str
    email_verified: bool
    created_at: datetime


class SessionOut(BaseModel):
    id: uuid.UUID
    created_at: datetime
    last_seen_at: datetime
    expires_at: datetime
    user_agent: str | None
    current: bool
