"""Raw mesh -> derived print mesh -> strict print gate -> binary STL + GLB preview.

Rules (CLAUDE.md, PRD §8.2):
- the raw mesh is never modified; every change happens on a copy and is listed in
  ``repairs`` in order;
- the gate reports measurements and pass/warn/fail per check. There is no invented overall
  quality score, and nothing here says how well the mesh matches the photos;
- an STL is written only for a mesh that passed every fail-level check, and it is reopened
  with an independent reader before it counts.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import trimesh
from numpy.typing import NDArray

from image2mesh_contracts import CheckStatus, QualityCheck, QualityReport
from image2mesh_geometry import __version__
from image2mesh_geometry.inspection import MeshInspection, inspect_mesh
from image2mesh_geometry.stl_check import StlError, read_binary_stl

GATE = "print-strict-1"
DIMENSION_TOLERANCE = 0.005  # 0.5 % of the requested longest side
REOPEN_TOLERANCE_MM = 1e-3  # float32 rounding in the STL
MAX_TRIANGLES = 2_000_000
MAX_STL_BYTES = 200 * 1024 * 1024

PASS, WARN, FAIL = CheckStatus.PASS, CheckStatus.WARN, CheckStatus.FAIL


@dataclass
class Prepared:
    mesh: trimesh.Trimesh
    inspection: MeshInspection
    repairs: list[str] = field(default_factory=list)


def _check(
    code: str,
    ok: bool,
    message: str,
    *,
    value: object = None,
    limit: object = None,
    warn_only: bool = False,
) -> QualityCheck:
    status = PASS if ok else (WARN if warn_only else FAIL)
    return QualityCheck.model_validate(
        {"code": code, "status": status, "message": message, "value": value, "limit": limit}
    )


def prepare(vertices: NDArray[np.float64], faces: NDArray[np.int64], longest_mm: float) -> Prepared:
    """Copy the raw mesh and make the documented, recorded repairs."""
    mesh = trimesh.Trimesh(vertices=vertices.copy(), faces=faces.copy(), process=False)
    repairs: list[str] = []
    if not np.all(np.isfinite(mesh.vertices)):
        return Prepared(mesh, inspect_mesh(mesh), repairs)  # the gate fails it; no repairs

    before = len(mesh.vertices)
    mesh.merge_vertices()
    if len(mesh.vertices) != before:
        repairs.append(f"Merged {before - len(mesh.vertices)} duplicate vertices.")
    keep = mesh.nondegenerate_faces()
    if not keep.all():
        mesh.update_faces(keep)
        repairs.append(f"Removed {int((~keep).sum())} zero-area triangles.")
    unique = mesh.unique_faces()
    if not unique.all():
        mesh.update_faces(unique)
        repairs.append(f"Removed {int((~unique).sum())} duplicate triangles.")
    before = len(mesh.vertices)
    mesh.remove_unreferenced_vertices()
    if len(mesh.vertices) != before:
        repairs.append(f"Removed {before - len(mesh.vertices)} unused vertices.")
    if len(mesh.faces) == 0:
        return Prepared(mesh, inspect_mesh(mesh), repairs)

    consistent = bool(mesh.is_winding_consistent)
    outward = consistent and bool(mesh.is_watertight) and float(mesh.volume) > 0
    if not outward:
        trimesh.repair.fix_normals(mesh)  # type: ignore[no-untyped-call] # trimesh 5.2.4 ships no annotations here
        repairs.append("Re-oriented triangles so normals are consistent and face outward.")

    extent = float(np.max(mesh.extents))
    if extent > 0 and np.isfinite(extent):
        factor = longest_mm / extent
        mesh.apply_scale(factor)  # type: ignore[no-untyped-call] # trimesh 5.2.4 ships no annotations here
        repairs.append(f"Scaled by {factor:.6g} so the longest side is {longest_mm:g} mm.")
        lo, hi = mesh.bounds
        offset = np.array([-(lo[0] + hi[0]) / 2, -(lo[1] + hi[1]) / 2, -lo[2]])
        mesh.apply_translation(offset)
        repairs.append("Centred on X/Y and placed on the build plate (Z = 0).")
    return Prepared(mesh, inspect_mesh(mesh), repairs)


def gate_checks(p: Prepared, longest_mm: float) -> list[QualityCheck]:
    i = p.inspection
    longest = max(i.bounds_extent) if i.finite_bounds else float("nan")
    deviation = abs(longest - longest_mm) / longest_mm if i.finite_bounds else float("inf")
    return [
        _check(
            "HAS_TRIANGLES",
            i.triangle_count >= 1,
            "The mesh has at least one triangle.",
            value=i.triangle_count,
        ),
        _check("FINITE_COORDINATES", i.finite_bounds, "All coordinates are finite numbers."),
        _check(
            "NONZERO_SIZE",
            i.finite_bounds and min(i.bounds_extent) > 0,
            "The mesh has size on every axis.",
            value=str(tuple(round(e, 3) for e in i.bounds_extent)),
        ),
        _check(
            "DIMENSIONS",
            deviation <= DIMENSION_TOLERANCE,
            "The longest side matches the requested size.",
            value=round(longest, 4) if i.finite_bounds else None,
            limit=longest_mm,
        ),
        _check(
            "NO_DEGENERATE_FACES",
            i.degenerate_faces == 0,
            "No zero-area triangles remain.",
            value=i.degenerate_faces,
            limit=0,
        ),
        _check(
            "WATERTIGHT",
            i.is_watertight,
            "Every edge is shared by exactly two triangles (closed, manifold surface).",
        ),
        _check(
            "CONSISTENT_WINDING",
            i.is_winding_consistent,
            "Neighbouring triangles face the same way.",
        ),
        _check(
            "SINGLE_SHELL",
            i.components <= 1,
            "The mesh is one connected part. Several parts print as separate pieces.",
            value=i.components,
            limit=1,
            warn_only=True,
        ),
        _check(
            "TRIANGLE_LIMIT",
            i.triangle_count <= MAX_TRIANGLES,
            "Triangle count is within the export limit.",
            value=i.triangle_count,
            limit=MAX_TRIANGLES,
        ),
    ]


def export_checks(stl: Path, p: Prepared) -> list[QualityCheck]:
    size = stl.stat().st_size
    checks = [
        _check(
            "STL_SIZE_LIMIT",
            size <= MAX_STL_BYTES,
            "The STL file is within the size limit.",
            value=size,
            limit=MAX_STL_BYTES,
        )
    ]
    try:
        facts = read_binary_stl(stl)
    except StlError as exc:
        checks.append(_check("STL_REOPEN", False, f"The STL could not be reopened: {exc}."))
        return checks
    lo, hi = p.mesh.bounds
    pairs = [*zip(facts.bounds_min, lo, strict=True), *zip(facts.bounds_max, hi, strict=True)]
    drift = max(abs(float(a) - float(b)) for a, b in pairs)
    reopened = (
        facts.triangles == p.inspection.triangle_count
        and facts.all_finite
        and facts.zero_area == 0
        and drift <= REOPEN_TOLERANCE_MM
    )
    checks.append(
        _check(
            "STL_REOPEN",
            reopened,
            "An independent reader reopened the STL with the same triangles and size.",
            value=facts.triangles,
            limit=p.inspection.triangle_count,
        )
    )
    return checks


def _bytes(exported: object) -> bytes:
    if not isinstance(exported, bytes):
        msg = "trimesh returned text for a binary format"
        raise TypeError(msg)
    return exported


@dataclass(frozen=True)
class Outcome:
    report: QualityReport
    stl: Path | None
    glb: Path | None


def _report(p: Prepared, checks: list[QualityCheck], stl: Path | None) -> QualityReport:
    i = p.inspection
    passed = not any(c.status is FAIL for c in checks)
    data = stl.read_bytes() if stl is not None and passed else None
    return QualityReport(
        gate=GATE,
        passed=passed,
        checks=tuple(checks),
        triangle_count=i.triangle_count,
        vertex_count=i.vertex_count,
        components=i.components,
        watertight=i.is_watertight,
        winding_consistent=i.is_winding_consistent,
        bounds_mm=i.bounds_extent if i.finite_bounds else (0.0, 0.0, 0.0),
        repairs=tuple(p.repairs),
        stl_sha256=hashlib.sha256(data).hexdigest() if data is not None else None,
        stl_bytes=len(data) if data is not None else None,
        geometry_version=f"image2mesh-geometry {__version__}, trimesh {trimesh.__version__}",
    )


def run(
    vertices: NDArray[np.float64],
    faces: NDArray[np.int64],
    longest_mm: float,
    out_dir: Path,
    *,
    on_stage: Callable[[str], None] | None = None,
) -> Outcome:
    """Prepare, gate, export. ``on_stage("quality"|"export")`` lets the job handler report
    the real step it is on."""
    prepared = prepare(vertices, faces, longest_mm)
    if on_stage is not None:
        on_stage("quality")
    checks = gate_checks(prepared, longest_mm)
    if any(c.status is FAIL for c in checks):
        return Outcome(_report(prepared, checks, None), None, None)
    if on_stage is not None:
        on_stage("export")
    stl = out_dir / "print.stl"
    stl.write_bytes(_bytes(prepared.mesh.export(file_type="stl")))
    checks += export_checks(stl, prepared)
    report = _report(prepared, checks, stl)
    if not report.passed:
        stl.unlink(missing_ok=True)
        return Outcome(report, None, None)
    glb = out_dir / "preview.glb"
    glb.write_bytes(_bytes(prepared.mesh.export(file_type="glb")))
    return Outcome(report, stl, glb)
