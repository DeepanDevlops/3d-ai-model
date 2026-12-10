"""Storage and signer dependencies, shared with modules that hand out signed links."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request

from image2mesh_api.storage import ObjectStore, Signer


def object_store(request: Request) -> ObjectStore:
    store: ObjectStore = request.app.state.object_store
    return store


def signer(request: Request) -> Signer:
    value: Signer = request.app.state.signer
    return value


StoreDep = Annotated[ObjectStore, Depends(object_store)]
SignerDep = Annotated[Signer, Depends(signer)]
