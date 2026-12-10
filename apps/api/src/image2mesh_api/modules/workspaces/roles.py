"""Workspace roles and the permission matrix (PB Phase 2: owner, admin, member).

This table is the single source of truth for authorization decisions inside a workspace.
It is enforced on the server for every request; the web app may use it only to hide buttons.

| Action            | owner | admin | member |
|-------------------|-------|-------|--------|
| view workspace    |   x   |   x   |   x    |
| view members      |   x   |   x   |   x    |
| rename workspace  |   x   |   x   |        |
| invite / revoke   |   x   |   x   |        |   (admin may invite members only)
| change roles      |   x   |       |        |   (never the owner's role)
| remove member     |   x   |   x   |        |   (admin: members only; non-owners may leave)
| create project    |   x   |   x   |   x    |
| rename / archive  |   x   |   x   |   x    |
| delete project    |   x   |   x   |        |
"""

from __future__ import annotations

from enum import Enum


class Role(str, Enum):
    OWNER = "owner"
    ADMIN = "admin"
    MEMBER = "member"


class Action(Enum):
    VIEW_WORKSPACE = "view_workspace"
    VIEW_MEMBERS = "view_members"
    RENAME_WORKSPACE = "rename_workspace"
    MANAGE_INVITATIONS = "manage_invitations"
    CHANGE_ROLES = "change_roles"
    REMOVE_MEMBERS = "remove_members"
    CREATE_PROJECT = "create_project"
    EDIT_PROJECT = "edit_project"
    DELETE_PROJECT = "delete_project"


_ALL = frozenset(Role)
_MANAGERS = frozenset({Role.OWNER, Role.ADMIN})

PERMISSIONS: dict[Action, frozenset[Role]] = {
    Action.VIEW_WORKSPACE: _ALL,
    Action.VIEW_MEMBERS: _ALL,
    Action.RENAME_WORKSPACE: _MANAGERS,
    Action.MANAGE_INVITATIONS: _MANAGERS,
    Action.CHANGE_ROLES: frozenset({Role.OWNER}),
    Action.REMOVE_MEMBERS: _MANAGERS,
    Action.CREATE_PROJECT: _ALL,
    Action.EDIT_PROJECT: _ALL,
    Action.DELETE_PROJECT: _MANAGERS,
}


def allowed(role: Role, action: Action) -> bool:
    return role in PERMISSIONS[action]


def can_invite_as(actor: Role, invited_role: Role) -> bool:
    if invited_role is Role.OWNER:
        return False
    if actor is Role.OWNER:
        return True
    return actor is Role.ADMIN and invited_role is Role.MEMBER


def can_change_role(actor: Role, target: Role, new_role: Role) -> bool:
    return actor is Role.OWNER and target is not Role.OWNER and new_role is not Role.OWNER


def can_remove(actor: Role, target: Role, *, is_self: bool) -> bool:
    if target is Role.OWNER:
        return False  # ownership transfer is not supported yet (D-26)
    if is_self:
        return True
    if actor is Role.OWNER:
        return True
    return actor is Role.ADMIN and target is Role.MEMBER
