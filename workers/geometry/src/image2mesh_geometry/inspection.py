"""Read-only mesh inspection: the first building block of the quality gate (STL-01..04).

Phase 1 proves the trimesh toolchain on Apple Silicon. Repair and export arrive in 4B/7.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import trimesh


@dataclass(frozen=True)
class MeshInspection:
    vertex_count: int
    triangle_count: int
    components: int
    is_watertight: bool
    is_winding_consistent: bool
    degenerate_faces: int
    bounds_extent: tuple[float, float, float]
    finite_bounds: bool


def _component_count(mesh: trimesh.Trimesh) -> int:
    # Not mesh.split(): in trimesh 5.2.4 split() builds submeshes with repair, which runs
    # fill_holes. Inspection must never modify geometry, so count from face adjacency only.
    if len(mesh.faces) == 0:
        return 0
    groups = trimesh.graph.connected_components(
        mesh.face_adjacency, nodes=np.arange(len(mesh.faces)), min_len=1, engine="scipy"
    )
    return len(groups)


def inspect_mesh(mesh: trimesh.Trimesh) -> MeshInspection:
    # Non-finite coordinates are a reportable defect (finite_bounds=False), not a crash:
    # silence numpy's arithmetic warnings while measuring them.
    with np.errstate(invalid="ignore", over="ignore"):
        extent = np.asarray(mesh.extents, dtype=float) if len(mesh.vertices) else np.zeros(3)
        areas = np.asarray(mesh.area_faces, dtype=float)
    return MeshInspection(
        vertex_count=len(mesh.vertices),
        triangle_count=len(mesh.faces),
        components=_component_count(mesh),
        is_watertight=bool(mesh.is_watertight),
        is_winding_consistent=bool(mesh.is_winding_consistent),
        degenerate_faces=int(np.count_nonzero(areas <= 1e-12)),
        bounds_extent=(float(extent[0]), float(extent[1]), float(extent[2])),
        finite_bounds=bool(np.all(np.isfinite(extent))),
    )


def mesh_from_arrays(
    vertices: tuple[tuple[float, float, float], ...], faces: tuple[tuple[int, int, int], ...]
) -> trimesh.Trimesh:
    # process=False keeps the input exactly as given: inspection must not repair silently.
    return trimesh.Trimesh(vertices=np.asarray(vertices), faces=np.asarray(faces), process=False)
