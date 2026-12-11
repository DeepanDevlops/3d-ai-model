"""Geometry stage handler: raw OBJ -> print gate -> STL + GLB, reported to the API."""

from __future__ import annotations

from image2mesh_common.job_client import JobContext, WorkError
from image2mesh_contracts import CompleteBody, JobStatus
from image2mesh_geometry import pipeline
from image2mesh_geometry.objfile import ObjError, read_obj


def handle(ctx: JobContext) -> CompleteBody:
    if ctx.claim.raw_mesh_url is None:
        raise WorkError("RAW_MESH_MISSING", "The raw model output is missing.", retryable=False)
    raw = ctx.api.download(ctx.claim.raw_mesh_url, ctx.workdir / "raw.obj")
    try:
        vertices, faces = read_obj(raw)
    except (ObjError, ValueError) as exc:
        raise WorkError(
            "RAW_MESH_INVALID", f"The raw mesh cannot be read: {exc}", retryable=False
        ) from exc

    def step(name: str) -> None:
        ctx.check_lease()
        target = JobStatus.QUALITY_CHECK if name == "quality" else JobStatus.EXPORTING
        ctx.api.progress(ctx.job_id, ctx.token, target)

    outcome = pipeline.run(
        vertices, faces, ctx.claim.settings.longest_dimension_mm, ctx.workdir, on_stage=step
    )
    ctx.check_lease()
    if outcome.stl is not None and outcome.glb is not None:
        ctx.api.put_artifact(ctx.job_id, ctx.token, "print_stl", outcome.stl)
        ctx.api.put_artifact(ctx.job_id, ctx.token, "preview_glb", outcome.glb)
    # A failed gate is reported as a completed stage with passed=false: the API fails the
    # job with PRINT_GATE_FAILED and keeps the report, and no STL is ever offered.
    return CompleteBody(lease_token=ctx.token, report=outcome.report)
