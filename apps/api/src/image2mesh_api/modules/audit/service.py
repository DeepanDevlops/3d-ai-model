"""Write audit events inside the caller's transaction, so the event and the change it
describes are committed (or rolled back) together."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.orm import Session

from image2mesh_api.modules.audit.models import AuditEvent


def record(
    db: Session,
    action: str,
    *,
    actor_user_id: uuid.UUID | None = None,
    workspace_id: uuid.UUID | None = None,
    target_type: str | None = None,
    target_id: uuid.UUID | None = None,
    request_id: str | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    db.add(
        AuditEvent(
            action=action,
            actor_user_id=actor_user_id,
            workspace_id=workspace_id,
            target_type=target_type,
            target_id=target_id,
            request_id=request_id,
            details=details or {},
        )
    )
