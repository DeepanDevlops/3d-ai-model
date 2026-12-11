"""Signed endpoints. The signature is the credential: no session cookie is needed, and the
signature is verified before any database lookup so an invalid link reveals nothing about
whether the resource exists (SEC-01, SEC-03).

PUT /api/v1/uploads/{upload_id}?expires=&signature=        raw image bytes (single use)
GET /api/v1/assets/{asset_id}/content?expires=&signature=   stored object
"""

from __future__ import annotations

import os
import tempfile
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Annotated, BinaryIO

from fastapi import APIRouter, Query, Request, status
from fastapi.responses import Response, StreamingResponse
from starlette.concurrency import run_in_threadpool

from image2mesh_api.config import Settings
from image2mesh_api.db import UowDep
from image2mesh_api.errors import AppError
from image2mesh_api.modules.assets import service
from image2mesh_api.modules.assets.deps import SignerDep, StoreDep
from image2mesh_api.storage import Purpose, Signer

router = APIRouter(prefix="/api/v1", tags=["storage"])

Expires = Annotated[int, Query(ge=0, le=2**40)]
Signature = Annotated[str, Query(pattern=r"^[0-9a-f]{64}$")]

SIGNED_MESSAGES = {
    "SIGNED_URL_INVALID": "This link is not valid.",
    "SIGNED_URL_EXPIRED": "This link has expired. Reload the page to get a new one.",
}


def _check(signer: Signer, purpose: Purpose, resource: uuid.UUID, expires: int, sig: str) -> None:
    problem = signer.verify(purpose, str(resource), expires, sig)
    if problem is not None:
        raise AppError(403, problem, SIGNED_MESSAGES[problem])


@router.put("/uploads/{upload_id}", status_code=status.HTTP_204_NO_CONTENT)
async def put_upload_bytes(
    upload_id: uuid.UUID,
    request: Request,
    uow: UowDep,
    store: StoreDep,
    signer: SignerDep,
    expires: Expires,
    signature: Signature,
) -> Response:
    _check(signer, "upload", upload_id, expires, signature)
    settings: Settings = request.app.state.settings
    limit = settings.upload_max_bytes
    declared = request.headers.get("content-length")
    if declared is not None and (not declared.isdigit() or int(declared) > limit):
        raise AppError(
            413, "FILE_TOO_LARGE", f"Files larger than {limit // 1_048_576} MB are not accepted."
        )

    incoming = settings.storage_dir / ".incoming"
    incoming.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, name = tempfile.mkstemp(dir=incoming, prefix="up-")
    path = Path(name)
    try:
        received = 0
        with os.fdopen(fd, "wb") as fh:
            async for chunk in request.stream():
                received += len(chunk)
                if received > limit:
                    raise AppError(
                        413,
                        "FILE_TOO_LARGE",
                        f"Files larger than {limit // 1_048_576} MB are not accepted.",
                    )
                fh.write(chunk)
        if received == 0:
            raise AppError(400, "EMPTY_UPLOAD", "The uploaded file is empty.")
        await run_in_threadpool(service.receive, uow.db, store, upload_id, path)
        await run_in_threadpool(uow.commit)
    finally:
        path.unlink(missing_ok=True)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _iter_file(fh: BinaryIO) -> Iterator[bytes]:
    with fh:
        yield from iter(lambda: fh.read(256 * 1024), b"")


@router.get("/assets/{asset_id}/content")
def get_asset_content(
    asset_id: uuid.UUID,
    uow: UowDep,
    store: StoreDep,
    signer: SignerDep,
    expires: Expires,
    signature: Signature,
) -> StreamingResponse:
    _check(signer, "download", asset_id, expires, signature)
    asset = service.get_stored(uow.db, asset_id)
    disposition = "attachment" if asset.kind in ("original", "print_stl", "raw_mesh") else "inline"
    filename = f"{asset.kind}-{asset.id}"
    if asset.kind == "print_stl":
        filename = f"image2mesh-{asset.job_id}.stl"
    return StreamingResponse(
        _iter_file(store.open(asset.storage_key)),
        media_type=asset.content_type,
        headers={
            "Content-Length": str(asset.size_bytes),
            "Content-Disposition": f'{disposition}; filename="{filename}"',
            "Cache-Control": "private, max-age=300",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
            "Cross-Origin-Resource-Policy": "cross-origin",
        },
    )
