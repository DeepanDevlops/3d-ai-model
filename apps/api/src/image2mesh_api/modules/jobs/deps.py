"""Dependencies for the jobs routes: the dispatcher and the worker credential (D-49)."""

from __future__ import annotations

import hmac
from typing import Annotated

from fastapi import Depends, Request

from image2mesh_api.config import Settings
from image2mesh_api.errors import AppError
from image2mesh_api.modules.jobs.dispatch import Dispatcher
from image2mesh_contracts import WorkStage


def dispatcher(request: Request) -> Dispatcher:
    value: Dispatcher = request.app.state.dispatcher
    return value


def worker_stage(request: Request) -> WorkStage:
    """Which kind of worker is calling. Each kind has its own bearer token; a token grants
    only that kind's internal calls, never any user route."""
    settings: Settings = request.app.state.settings
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() == "bearer" and token:
        tokens = {
            WorkStage.INFERENCE: settings.inference_worker_token.get_secret_value(),
            WorkStage.GEOMETRY: settings.geometry_worker_token.get_secret_value(),
        }
        for stage, expected in tokens.items():
            if hmac.compare_digest(token.encode(), expected.encode()):
                return stage
    raise AppError(401, "WORKER_AUTH_REQUIRED", "A valid worker credential is required.")


DispatcherDep = Annotated[Dispatcher, Depends(dispatcher)]
WorkerStage = Annotated[WorkStage, Depends(worker_stage)]
