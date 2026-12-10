"""Import every module's tables so ``Base.metadata`` is complete.

Used by Alembic (migrations/env.py) and the schema drift test. Application code does not
need it.
"""

from __future__ import annotations

from image2mesh_api.db import Base
from image2mesh_api.modules.audit import models as audit_models
from image2mesh_api.modules.identity import models as identity_models
from image2mesh_api.modules.projects import models as project_models
from image2mesh_api.modules.workspaces import models as workspace_models

__all__ = ["Base", "audit_models", "identity_models", "project_models", "workspace_models"]
