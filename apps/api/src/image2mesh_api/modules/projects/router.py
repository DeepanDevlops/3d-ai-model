"""/api/v1/projects endpoints."""

from __future__ import annotations

import logging
import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Query, status

from image2mesh_api import pagination
from image2mesh_api.db import UowDep
from image2mesh_api.modules.assets import service as assets
from image2mesh_api.modules.assets.deps import StoreDep
from image2mesh_api.modules.identity.deps import CurrentUser
from image2mesh_api.modules.projects import service
from image2mesh_api.modules.projects.models import Project
from image2mesh_api.modules.projects.schemas import (
    DeletionScheduled,
    ProjectCreate,
    ProjectOut,
    ProjectPage,
    ProjectUpdate,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/projects", tags=["projects"])


def _visible_status(value: str) -> Literal["active", "archived"]:
    if value == "active":
        return "active"
    if value == "archived":
        return "archived"
    # The service filters deleted projects out; reaching this is a bug, not a client error.
    raise RuntimeError(f"project with status {value!r} must not be returned")


def _out(p: Project) -> ProjectOut:
    return ProjectOut(
        id=p.id,
        workspace_id=p.workspace_id,
        name=p.name,
        status=_visible_status(p.status),
        created_at=p.created_at,
        updated_at=p.updated_at,
        archived_at=p.archived_at,
    )


@router.post("", status_code=status.HTTP_201_CREATED, response_model=ProjectOut)
def create_project(body: ProjectCreate, auth: CurrentUser, uow: UowDep) -> ProjectOut:
    project = service.create(uow, auth, body.workspace_id, body.name)
    uow.commit()
    return _out(project)


@router.get("", response_model=ProjectPage)
def list_projects(
    auth: CurrentUser,
    uow: UowDep,
    *,
    workspace_id: uuid.UUID,
    limit: Annotated[int, Query(ge=1, le=pagination.MAX_LIMIT)] = pagination.DEFAULT_LIMIT,
    cursor: Annotated[str | None, Query(max_length=200)] = None,
    include_archived: bool = False,
) -> ProjectPage:
    items, next_cursor = service.list_page(
        uow.db,
        auth,
        workspace_id,
        limit=limit,
        cursor=cursor,
        include_archived=include_archived,
    )
    return ProjectPage(items=[_out(p) for p in items], next_cursor=next_cursor)


@router.get("/{project_id}", response_model=ProjectOut)
def get_project(project_id: uuid.UUID, auth: CurrentUser, uow: UowDep) -> ProjectOut:
    return _out(service.get(uow.db, auth, project_id))


@router.patch("/{project_id}", response_model=ProjectOut)
def update_project(
    project_id: uuid.UUID, body: ProjectUpdate, auth: CurrentUser, uow: UowDep
) -> ProjectOut:
    project = service.update(uow, auth, project_id, name=body.name, status=body.status)
    uow.commit()
    return _out(project)


@router.delete(
    "/{project_id}", status_code=status.HTTP_202_ACCEPTED, response_model=DeletionScheduled
)
def delete_project(
    project_id: uuid.UUID, auth: CurrentUser, uow: UowDep, store: StoreDep
) -> DeletionScheduled:
    service.delete(uow, auth, project_id)
    uow.commit()
    # Delete stored files now; anything that fails is retried by the maintenance command.
    try:
        assets.expire_uploads(uow.db, store, project_id=project_id)
        assets.purge_pending(uow.db, store, project_id=project_id, request_id=uow.request_id)
        uow.commit()
    except Exception:
        uow.db.rollback()
        logger.exception("purge after project deletion failed; maintenance will retry")
    return DeletionScheduled(project_id=project_id)
