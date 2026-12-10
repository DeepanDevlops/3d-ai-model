"""Workspace service: tenancy boundary, membership, roles and invitations.

Tenant rule (SEC-01): every lookup is scoped by the caller's membership. A caller who is not a
member of a workspace gets ``not_found()`` for it and for anything inside it, exactly as for
an id that does not exist. A member who lacks a permission gets 403, because they already
know the workspace exists.
"""

from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from image2mesh_api import tokens
from image2mesh_api.db import UnitOfWork, utcnow
from image2mesh_api.errors import AppError, not_found
from image2mesh_api.mail import MailMessage
from image2mesh_api.modules.audit import service as audit
from image2mesh_api.modules.identity import service as identity
from image2mesh_api.modules.identity.service import Authenticated
from image2mesh_api.modules.workspaces.models import (
    Workspace,
    WorkspaceInvitation,
    WorkspaceMember,
)
from image2mesh_api.modules.workspaces.roles import (
    Action,
    Role,
    allowed,
    can_change_role,
    can_invite_as,
    can_remove,
)

INVITATION_TTL = timedelta(days=7)


def forbidden() -> AppError:
    return AppError(403, "FORBIDDEN", "Your role in this workspace does not allow this action.")


# --------------------------------------------------------------------------- access checks


def role_of(db: Session, workspace_id: uuid.UUID, user_id: uuid.UUID) -> Role | None:
    value = db.execute(
        select(WorkspaceMember.role)
        .join(Workspace, Workspace.id == WorkspaceMember.workspace_id)
        .where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == user_id,
            Workspace.status == "active",
        )
    ).scalar_one_or_none()
    return Role(value) if value is not None else None


def require(db: Session, workspace_id: uuid.UUID, user_id: uuid.UUID, action: Action) -> Role:
    """The one authorization gate for anything inside a workspace."""
    role = role_of(db, workspace_id, user_id)
    if role is None:
        raise not_found()
    if not allowed(role, action):
        raise forbidden()
    return role


# --------------------------------------------------------------------------- workspaces


def create_workspace(uow: UnitOfWork, user_id: uuid.UUID, name: str) -> Workspace:
    workspace = Workspace(name=name, created_by=user_id)
    uow.db.add(workspace)
    uow.db.flush()
    uow.db.add(WorkspaceMember(workspace_id=workspace.id, user_id=user_id, role=Role.OWNER.value))
    audit.record(
        uow.db,
        "workspace.created",
        actor_user_id=user_id,
        workspace_id=workspace.id,
        target_type="workspace",
        target_id=workspace.id,
        request_id=uow.request_id,
    )
    uow.db.flush()
    return workspace


def list_for_user(db: Session, user_id: uuid.UUID) -> list[tuple[Workspace, Role]]:
    rows = db.execute(
        select(Workspace, WorkspaceMember.role)
        .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
        .where(WorkspaceMember.user_id == user_id, Workspace.status == "active")
        .order_by(Workspace.created_at, Workspace.id)
    )
    return [(ws, Role(role)) for ws, role in rows.tuples()]


def get(db: Session, auth: Authenticated, workspace_id: uuid.UUID) -> tuple[Workspace, Role]:
    role = require(db, workspace_id, auth.user_id, Action.VIEW_WORKSPACE)
    workspace = db.get(Workspace, workspace_id)
    if workspace is None:  # pragma: no cover - membership implies existence (FK)
        raise not_found()
    return workspace, role


def rename(
    uow: UnitOfWork, auth: Authenticated, workspace_id: uuid.UUID, name: str
) -> tuple[Workspace, Role]:
    role = require(uow.db, workspace_id, auth.user_id, Action.RENAME_WORKSPACE)
    workspace = uow.db.get(Workspace, workspace_id)
    if workspace is None:  # pragma: no cover
        raise not_found()
    old = workspace.name
    workspace.name = name
    audit.record(
        uow.db,
        "workspace.renamed",
        actor_user_id=auth.user_id,
        workspace_id=workspace_id,
        target_type="workspace",
        target_id=workspace_id,
        request_id=uow.request_id,
        details={"name_changed": old != name},
    )
    uow.db.flush()
    return workspace, role


# --------------------------------------------------------------------------- members


def list_members(
    db: Session, auth: Authenticated, workspace_id: uuid.UUID
) -> list[tuple[WorkspaceMember, str]]:
    require(db, workspace_id, auth.user_id, Action.VIEW_MEMBERS)
    members = list(
        db.execute(
            select(WorkspaceMember)
            .where(WorkspaceMember.workspace_id == workspace_id)
            .order_by(WorkspaceMember.created_at, WorkspaceMember.user_id)
        ).scalars()
    )
    emails = identity.emails_for(db, [m.user_id for m in members])
    return [(m, emails.get(m.user_id, "")) for m in members]


def _member(db: Session, workspace_id: uuid.UUID, user_id: uuid.UUID) -> WorkspaceMember | None:
    return db.get(WorkspaceMember, (workspace_id, user_id), with_for_update=True)


def change_role(
    uow: UnitOfWork,
    auth: Authenticated,
    workspace_id: uuid.UUID,
    target_user_id: uuid.UUID,
    new_role: Role,
) -> tuple[WorkspaceMember, str]:
    actor = require(uow.db, workspace_id, auth.user_id, Action.VIEW_MEMBERS)
    target = _member(uow.db, workspace_id, target_user_id)
    if target is None:
        raise not_found()
    if not allowed(actor, Action.CHANGE_ROLES):
        raise forbidden()
    old = Role(target.role)
    if not can_change_role(actor, old, new_role):
        raise AppError(409, "OWNER_ROLE_IMMUTABLE", "The workspace owner's role cannot be changed.")
    target.role = new_role.value
    audit.record(
        uow.db,
        "member.role_changed",
        actor_user_id=auth.user_id,
        workspace_id=workspace_id,
        target_type="user",
        target_id=target_user_id,
        request_id=uow.request_id,
        details={"from": old.value, "to": new_role.value},
    )
    uow.db.flush()
    return target, identity.emails_for(uow.db, [target_user_id]).get(target_user_id, "")


def remove_member(
    uow: UnitOfWork, auth: Authenticated, workspace_id: uuid.UUID, target_user_id: uuid.UUID
) -> None:
    actor = require(uow.db, workspace_id, auth.user_id, Action.VIEW_MEMBERS)
    target = _member(uow.db, workspace_id, target_user_id)
    if target is None:
        raise not_found()
    is_self = target_user_id == auth.user_id
    target_role = Role(target.role)
    if target_role is Role.OWNER:
        raise AppError(409, "OWNER_CANNOT_LEAVE", "The workspace owner cannot be removed.")
    if not can_remove(actor, target_role, is_self=is_self):
        raise forbidden()
    uow.db.delete(target)
    audit.record(
        uow.db,
        "member.left" if is_self else "member.removed",
        actor_user_id=auth.user_id,
        workspace_id=workspace_id,
        target_type="user",
        target_id=target_user_id,
        request_id=uow.request_id,
        details={"role": target_role.value},
    )


# --------------------------------------------------------------------------- invitations


def invite(
    uow: UnitOfWork,
    auth: Authenticated,
    workspace_id: uuid.UUID,
    *,
    email: str,
    role: Role,
    web_base_url: str,
) -> WorkspaceInvitation:
    actor = require(uow.db, workspace_id, auth.user_id, Action.MANAGE_INVITATIONS)
    if not can_invite_as(actor, role):
        raise forbidden()
    existing_user = identity.user_id_for_email(uow.db, email)
    # Members are already visible to the inviter, so this reveals nothing new.
    if existing_user is not None and role_of(uow.db, workspace_id, existing_user) is not None:
        raise AppError(409, "ALREADY_MEMBER", "This person is already a member.")
    now = utcnow()
    uow.db.execute(
        update(WorkspaceInvitation)
        .where(
            WorkspaceInvitation.workspace_id == workspace_id,
            WorkspaceInvitation.email == email,
            WorkspaceInvitation.accepted_at.is_(None),
            WorkspaceInvitation.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )
    token, token_hash = tokens.new_token()
    invitation = WorkspaceInvitation(
        workspace_id=workspace_id,
        email=email,
        role=role.value,
        token_hash=token_hash,
        invited_by=auth.user_id,
        expires_at=now + INVITATION_TTL,
    )
    uow.db.add(invitation)
    uow.db.flush()
    workspace = uow.db.get(Workspace, workspace_id)
    ws_name = workspace.name if workspace else "a workspace"
    uow.send_after_commit(
        MailMessage(
            to=email,
            subject="Image2Mesh AI: workspace invitation",
            body=(
                f'You have been invited to join the workspace "{ws_name}" as {role.value}.\n\n'
                f"Sign in (or create an account with this email address) and accept here:\n"
                f"{web_base_url.rstrip('/')}/invitations/accept?token={token}\n\n"
                f"The invitation expires in {INVITATION_TTL.days} days."
            ),
            template="workspace_invitation",
        )
    )
    audit.record(
        uow.db,
        "invitation.created",
        actor_user_id=auth.user_id,
        workspace_id=workspace_id,
        target_type="invitation",
        target_id=invitation.id,
        request_id=uow.request_id,
        details={"role": role.value},
    )
    return invitation


def list_invitations(
    db: Session, auth: Authenticated, workspace_id: uuid.UUID
) -> list[WorkspaceInvitation]:
    require(db, workspace_id, auth.user_id, Action.MANAGE_INVITATIONS)
    return list(
        db.execute(
            select(WorkspaceInvitation)
            .where(
                WorkspaceInvitation.workspace_id == workspace_id,
                WorkspaceInvitation.accepted_at.is_(None),
                WorkspaceInvitation.revoked_at.is_(None),
                WorkspaceInvitation.expires_at > utcnow(),
            )
            .order_by(WorkspaceInvitation.created_at.desc())
        ).scalars()
    )


def revoke_invitation(
    uow: UnitOfWork, auth: Authenticated, workspace_id: uuid.UUID, invitation_id: uuid.UUID
) -> None:
    require(uow.db, workspace_id, auth.user_id, Action.MANAGE_INVITATIONS)
    invitation = uow.db.get(WorkspaceInvitation, invitation_id)
    if (
        invitation is None
        or invitation.workspace_id != workspace_id
        or invitation.accepted_at is not None
        or invitation.revoked_at is not None
    ):
        raise not_found()
    invitation.revoked_at = utcnow()
    audit.record(
        uow.db,
        "invitation.revoked",
        actor_user_id=auth.user_id,
        workspace_id=workspace_id,
        target_type="invitation",
        target_id=invitation_id,
        request_id=uow.request_id,
    )


def accept_invitation(uow: UnitOfWork, auth: Authenticated, token: str) -> tuple[Workspace, Role]:
    invalid = AppError(400, "INVALID_TOKEN", "This invitation is invalid or has expired.")
    if not tokens.well_formed(token):
        raise invalid
    invitation = uow.db.execute(
        select(WorkspaceInvitation)
        .where(WorkspaceInvitation.token_hash == tokens.digest(token))
        .with_for_update()
    ).scalar_one_or_none()
    now = utcnow()
    if (
        invitation is None
        or invitation.accepted_at is not None
        or invitation.revoked_at is not None
        or invitation.expires_at <= now
        # An invitation can only be used by the address it was sent to; anyone else gets the
        # same answer as for a made-up token.
        or invitation.email != auth.email
    ):
        raise invalid
    workspace = uow.db.get(Workspace, invitation.workspace_id)
    if workspace is None or workspace.status != "active":
        raise invalid
    invitation.accepted_at = now
    current = role_of(uow.db, workspace.id, auth.user_id)
    if current is not None:
        return workspace, current
    role = Role(invitation.role)
    uow.db.add(WorkspaceMember(workspace_id=workspace.id, user_id=auth.user_id, role=role.value))
    audit.record(
        uow.db,
        "member.added",
        actor_user_id=auth.user_id,
        workspace_id=workspace.id,
        target_type="user",
        target_id=auth.user_id,
        request_id=uow.request_id,
        details={"role": role.value, "invitation_id": str(invitation.id)},
    )
    uow.db.flush()
    return workspace, role
