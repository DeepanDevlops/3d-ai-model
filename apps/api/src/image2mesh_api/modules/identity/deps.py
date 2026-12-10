"""Request dependencies other modules use to require a signed-in user."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request

from image2mesh_api.db import UowDep
from image2mesh_api.errors import AppError
from image2mesh_api.modules.identity.service import Authenticated, authenticate

SESSION_COOKIE = "i2m_session"


def current_user(request: Request, uow: UowDep) -> Authenticated:
    token = request.cookies.get(SESSION_COOKIE)
    auth = authenticate(uow.db, token) if token else None
    if auth is None:
        raise AppError(401, "UNAUTHENTICATED", "Sign in to continue.")
    return auth


CurrentUser = Annotated[Authenticated, Depends(current_user)]
