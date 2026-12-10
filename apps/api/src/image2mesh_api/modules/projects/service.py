"""Project service. Every operation goes through ``workspaces.service.require`` first.

Lookup order for a project id: load the project (ignoring deleted ones), then check the
caller's membership of *its* workspace. A missing project and a project in a workspace the
caller does not belong to both raise the same ``not_found()``.

Deletion (FR-003): the project is marked ``deleted`` immediately (it disappears from every
endpoint) and a ``project.deletion_requested`` audit event is written. Purging stored
artifacts is added with object storage in Phase 3; in Phase 2 a project has no artifacts.
"""

from __future__ import annotations

import uuid

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from image2mesh_api import pagination
from image2mesh_api.db import UnitOfWork, utcnow
from image2mesh_api.errors import not_found
from image2mesh_api.modules.audit import service as audit
from image2mesh_api.modules.identity.service import Authenticated
from image2mesh_api.modules.projects.models import Project
from image2mesh_api.modules.workspaces import service as workspaces
from image2mesh_api.modules.workspaces.roles import Action


def _load(db: Session, auth: Authenticated, project_id: uuid.UUID, action: Action) -> Project:
    project = db.execute(
        select(Project)
        .where(Project.id == project_id, Project.status != "deleted")
        .with_for_update()
    ).scalar_one_or_none()
    if project is None:
        raise not_found()
    workspaces.require(db, project.workspace_id, auth.user_id, action)
    return project


def create(uow: UnitOfWork, auth: Authenticated, workspace_id: uuid.UUID, name: str) -> Project:
    workspaces.require(uow.db, workspace_id, auth.user_id, Action.CREATE_PROJECT)
    project = Project(workspace_id=workspace_id, name=name, created_by=auth.user_id)
    uow.db.add(project)
    uow.db.flush()
    audit.record(
        uow.db,
        "project.created",
        actor_user_id=auth.user_id,
        workspace_id=workspace_id,
        target_type="project",
        target_id=project.id,
        request_id=uow.request_id,
    )
    uow.db.flush()
    uow.db.refresh(project)
    return project


def get(db: Session, auth: Authenticated, project_id: uuid.UUID) -> Project:
    return _load(db, auth, project_id, Action.VIEW_WORKSPACE)


def list_page(
    db: Session,
    auth: Authenticated,
    workspace_id: uuid.UUID,
    *,
    limit: int,
    cursor: str | None,
    include_archived: bool,
) -> tuple[list[Project], str | None]:
    workspaces.require(db, workspace_id, auth.user_id, Action.VIEW_WORKSPACE)
    stmt = select(Project).where(
        Project.workspace_id == workspace_id,
        Project.status.in_(["active", "archived"] if include_archived else ["active"]),
    )
    if cursor is not None:
        after = pagination.decode(cursor)
        stmt = stmt.where(
            or_(
                Project.created_at < after.created_at,
                and_(Project.created_at == after.created_at, Project.id < after.id),
            )
        )
    rows = list(
        db.execute(
            stmt.order_by(Project.created_at.desc(), Project.id.desc()).limit(limit + 1)
        ).scalars()
    )
    page, more = rows[:limit], len(rows) > limit
    next_cursor = (
        pagination.encode(pagination.Cursor(page[-1].created_at, page[-1].id))
        if more and page
        else None
    )
    return page, next_cursor


def update(
    uow: UnitOfWork,
    auth: Authenticated,
    project_id: uuid.UUID,
    *,
    name: str | None,
    status: str | None,
) -> Project:
    project = _load(uow.db, auth, project_id, Action.EDIT_PROJECT)
    if name is not None and name != project.name:
        project.name = name
        audit.record(
            uow.db,
            "project.renamed",
            actor_user_id=auth.user_id,
            workspace_id=project.workspace_id,
            target_type="project",
            target_id=project.id,
            request_id=uow.request_id,
        )
    if status is not None and status != project.status:
        project.status = status
        project.archived_at = utcnow() if status == "archived" else None
        audit.record(
            uow.db,
            "project.archived" if status == "archived" else "project.restored",
            actor_user_id=auth.user_id,
            workspace_id=project.workspace_id,
            target_type="project",
            target_id=project.id,
            request_id=uow.request_id,
        )
    uow.db.flush()
    uow.db.refresh(project)
    return project


def delete(uow: UnitOfWork, auth: Authenticated, project_id: uuid.UUID) -> None:
    project = _load(uow.db, auth, project_id, Action.DELETE_PROJECT)
    project.status = "deleted"
    project.deleted_at = utcnow()
    audit.record(
        uow.db,
        "project.deletion_requested",
        actor_user_id=auth.user_id,
        workspace_id=project.workspace_id,
        target_type="project",
        target_id=project.id,
        request_id=uow.request_id,
        details={"artifact_purge": "not_applicable_until_phase_3"},
    )
