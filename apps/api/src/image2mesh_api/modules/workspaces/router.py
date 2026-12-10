"""/api/v1/workspaces and /api/v1/invitations endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Request, Response, status

from image2mesh_api.db import UowDep
from image2mesh_api.modules.identity.deps import CurrentUser
from image2mesh_api.modules.workspaces import service
from image2mesh_api.modules.workspaces.models import Workspace, WorkspaceInvitation
from image2mesh_api.modules.workspaces.roles import Role
from image2mesh_api.modules.workspaces.schemas import (
    InvitationAccept,
    InvitationCreate,
    InvitationOut,
    MemberOut,
    MemberRoleUpdate,
    WorkspaceCreate,
    WorkspaceOut,
    WorkspaceUpdate,
)

router = APIRouter(prefix="/api/v1/workspaces", tags=["workspaces"])
invitations_router = APIRouter(prefix="/api/v1/invitations", tags=["workspaces"])


def _ws_out(workspace: Workspace, role: Role) -> WorkspaceOut:
    return WorkspaceOut(
        id=workspace.id, name=workspace.name, role=role, created_at=workspace.created_at
    )


def _inv_out(inv: WorkspaceInvitation) -> InvitationOut:
    return InvitationOut(
        id=inv.id,
        email=inv.email,
        role=Role(inv.role),
        created_at=inv.created_at,
        expires_at=inv.expires_at,
    )


@router.get("", response_model=list[WorkspaceOut])
def list_workspaces(auth: CurrentUser, uow: UowDep) -> list[WorkspaceOut]:
    return [_ws_out(ws, role) for ws, role in service.list_for_user(uow.db, auth.user_id)]


@router.post("", status_code=status.HTTP_201_CREATED, response_model=WorkspaceOut)
def create_workspace(body: WorkspaceCreate, auth: CurrentUser, uow: UowDep) -> WorkspaceOut:
    workspace = service.create_workspace(uow, auth.user_id, body.name)
    uow.commit()
    return _ws_out(workspace, Role.OWNER)


@router.get("/{workspace_id}", response_model=WorkspaceOut)
def get_workspace(workspace_id: uuid.UUID, auth: CurrentUser, uow: UowDep) -> WorkspaceOut:
    return _ws_out(*service.get(uow.db, auth, workspace_id))


@router.patch("/{workspace_id}", response_model=WorkspaceOut)
def rename_workspace(
    workspace_id: uuid.UUID, body: WorkspaceUpdate, auth: CurrentUser, uow: UowDep
) -> WorkspaceOut:
    workspace, role = service.rename(uow, auth, workspace_id, body.name)
    uow.commit()
    return _ws_out(workspace, role)


@router.get("/{workspace_id}/members", response_model=list[MemberOut])
def list_members(workspace_id: uuid.UUID, auth: CurrentUser, uow: UowDep) -> list[MemberOut]:
    return [
        MemberOut(user_id=m.user_id, email=email, role=Role(m.role), joined_at=m.created_at)
        for m, email in service.list_members(uow.db, auth, workspace_id)
    ]


@router.patch("/{workspace_id}/members/{user_id}", response_model=MemberOut)
def change_member_role(
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    body: MemberRoleUpdate,
    auth: CurrentUser,
    uow: UowDep,
) -> MemberOut:
    member, email = service.change_role(uow, auth, workspace_id, user_id, Role(body.role))
    uow.commit()
    return MemberOut(
        user_id=member.user_id,
        email=email,
        role=Role(member.role),
        joined_at=member.created_at,
    )


@router.delete("/{workspace_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_member(
    workspace_id: uuid.UUID, user_id: uuid.UUID, auth: CurrentUser, uow: UowDep
) -> Response:
    service.remove_member(uow, auth, workspace_id, user_id)
    uow.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{workspace_id}/invitations",
    status_code=status.HTTP_201_CREATED,
    response_model=InvitationOut,
)
def create_invitation(
    workspace_id: uuid.UUID,
    body: InvitationCreate,
    request: Request,
    auth: CurrentUser,
    uow: UowDep,
) -> InvitationOut:
    invitation = service.invite(
        uow,
        auth,
        workspace_id,
        email=body.email,
        role=Role(body.role),
        web_base_url=request.app.state.settings.web_base_url,
    )
    uow.commit()
    return _inv_out(invitation)


@router.get("/{workspace_id}/invitations", response_model=list[InvitationOut])
def list_invitations(
    workspace_id: uuid.UUID, auth: CurrentUser, uow: UowDep
) -> list[InvitationOut]:
    return [_inv_out(i) for i in service.list_invitations(uow.db, auth, workspace_id)]


@router.delete(
    "/{workspace_id}/invitations/{invitation_id}", status_code=status.HTTP_204_NO_CONTENT
)
def revoke_invitation(
    workspace_id: uuid.UUID, invitation_id: uuid.UUID, auth: CurrentUser, uow: UowDep
) -> Response:
    service.revoke_invitation(uow, auth, workspace_id, invitation_id)
    uow.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@invitations_router.post("/accept", response_model=WorkspaceOut)
def accept_invitation(body: InvitationAccept, auth: CurrentUser, uow: UowDep) -> WorkspaceOut:
    workspace, role = service.accept_invitation(uow, auth, body.token)
    uow.commit()
    return _ws_out(workspace, role)
