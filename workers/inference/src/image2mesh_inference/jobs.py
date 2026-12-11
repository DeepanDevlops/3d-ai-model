"""Inference stage handler: inputs -> adapter -> raw mesh (OBJ) + provenance."""

from __future__ import annotations

import hashlib
import time
import uuid
from pathlib import Path

from image2mesh_common.job_client import Handler, JobContext, WorkError
from image2mesh_contracts import CompleteBody, ProvenanceBody
from image2mesh_inference import __version__
from image2mesh_inference.adapters.base import (
    AdapterFailure,
    GenerationRequest,
    InputImage,
    RawMesh,
    ReconstructionAdapter,
    ReportsRunInfo,
)


def write_obj(mesh: RawMesh, path: Path) -> Path:
    """The raw output exactly as the adapter returned it (no repair, no scaling)."""
    with path.open("w", encoding="ascii") as fh:
        fh.write("# image2mesh raw model output (model units, unmodified)\n")
        fh.writelines(f"v {x!r} {y!r} {z!r}\n" for x, y, z in mesh.vertices)
        fh.writelines(f"f {a + 1} {b + 1} {c + 1}\n" for a, b, c in mesh.faces)
    return path


def job_seed(job_id: str) -> int:
    """Fixed per job, so a retry of the same job reproduces the same raw output."""
    return uuid.UUID(job_id).int % (2**31)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def make_handler(adapters: dict[str, ReconstructionAdapter]) -> Handler:
    def handle(ctx: JobContext) -> CompleteBody:
        adapter = adapters.get(ctx.claim.model_id)
        if adapter is None:
            raise WorkError(
                "ADAPTER_NOT_SERVED", "This worker does not serve the engine.", retryable=True
            )
        images = []
        for n, ref in enumerate(ctx.claim.inputs):
            path = ctx.api.download(ref.url, ctx.workdir / f"input-{n}.png", sha256=ref.sha256)
            images.append(
                InputImage(view_role=ref.view_role, sha256=ref.sha256, local_path=str(path))
            )
        request = GenerationRequest(images=tuple(images), seed=job_seed(ctx.job_id))
        rejection = adapter.validate_capabilities(request)
        if rejection is not None:
            raise WorkError("ADAPTER_REJECTED", rejection.message, retryable=False)
        ctx.check_lease()
        started = time.monotonic()
        try:
            mesh = adapter.normalize_output(adapter.generate(request))
        except AdapterFailure as exc:
            raise WorkError(exc.code, exc.message, retryable=exc.retryable) from None
        runtime = round(time.monotonic() - started, 3)
        ctx.check_lease()
        raw = write_obj(mesh, ctx.workdir / "raw.obj")
        ctx.api.put_artifact(ctx.job_id, ctx.token, "raw_mesh", raw)
        meta = adapter.metadata()
        info = adapter.last_run_info() if isinstance(adapter, ReportsRunInfo) else None
        return CompleteBody(
            lease_token=ctx.token,
            provenance=ProvenanceBody(
                model_id=meta.model_id,
                model_version=meta.version,
                is_mock=meta.is_mock,
                worker_version=__version__,
                license_id=meta.license_id,
                seed=request.seed,
                runtime_seconds=runtime,
                input_sha256=tuple(i.sha256 for i in images),
                raw_mesh_sha256=_sha256(raw),
                raw_vertices=len(mesh.vertices),
                raw_faces=len(mesh.faces),
                code_revision=info.code_revision if info else None,
                checkpoint_revision=info.checkpoint_revision if info else None,
                checkpoint_sha256=info.checkpoint_sha256 if info else None,
                vram_peak_gb=info.vram_peak_gb if info else None,
            ),
        )

    return handle
