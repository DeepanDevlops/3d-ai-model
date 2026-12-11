# Geometry Processing (planned)

## Toolchain (ADR-0006)
- **trimesh** is the primary library: MIT, pure Python ≥3.10, binary STL/GLB import and export, `is_watertight`, `split`, winding and normal repair (verified 2026-12-10 from trimesh.org, docs version 5.2.4). Exact version is pinned in Phase 1.
- **PyMeshLab** is a candidate for remeshing and decimation in Phase 7. It is **GPL-3.0**. Apple Silicon wheel availability is not stated on the README, so it needs a licence review (it runs inside our own worker and is not distributed, but this still needs sign-off) and an install test.
- **Blender (bpy)** is a candidate for retopology later. It is GPL and heavy, and is evaluated only if trimesh/PyMeshLab are insufficient.
- The local Python is 3.10.13, which meets trimesh's ≥3.10 requirement.

## Pipeline principles
- The raw mesh is immutable. Every operation produces a new versioned asset with parameters and tool versions recorded (GEO-01).
- Every operation is followed by validation (PRD §2.3).
- A shape-change tolerance is checked after repair or decimation, and the job fails safely if it is exceeded (GEO-04).
- Presets: Draft, Balanced, Detail, Custom. Triangle budgets are **not** hard-coded until benchmark data exists (PRD §8.1).

## Purpose validation profiles
| Profile | Checks | Phase | MVP status |
|---|---|---|---|
| 3D_PRINT | STL-01…07, wall-thickness advisory, shells | 4B (basic), 7, 9 | Target |
| GAMING_REALTIME | polygon budget, topology, UV/material, LOD | 9+ | Planned |
| WEBSITE_GLTF | GLB size, texture and polygon budget | 9+ | Planned |
| ANIMATION_RIGGING | hierarchy, pivots, topology. No rig claims | 9+ | Planned |
| AR_VR | performance budgets, scale metadata (format: D-14) | 9+ | Planned |
| GENERAL_EDITABLE | names, transforms, hierarchy, provenance | 8–9 | Planned |

## STL behaviour
Binary STL in millimetres. Every STL is reopened by an independent parser before it is offered. Multi-part output gives one STL per part plus a JSON manifest. A combined multi-shell STL is optional and carries a slicer-behaviour warning.

## Implemented in Phase 1
`workers/geometry/src/image2mesh_geometry/inspection.py`: read-only `inspect_mesh()` reporting vertex/triangle counts, connected components, watertight, winding consistency, degenerate (zero-area) faces, bounds extent and whether the bounds are finite. Unit tests cover a closed box, an open box, two separate boxes, a degenerate face and non-finite coordinates.

**Finding (trimesh 5.2.4):** `Trimesh.split()` builds sub-meshes with repair enabled, which runs `fill_holes`. Calling it would silently modify geometry. Inspection counts components from face adjacency instead (`trimesh.graph.connected_components`, scipy engine) and never repairs. Any later use of `split()` must pass explicit no-repair options or be avoided.

Dependencies: trimesh 5.2.4, numpy 2.2.6 and scipy 1.15.3. trimesh needs a graph backend for connectivity, and scipy is the one chosen.

## Implemented in Phase 4B (basic print path, D-52)
`workers/geometry/src/image2mesh_geometry/`:
1. `objfile.py` reads the raw mesh (OBJ `v`/`f` only, polygon fan, bounded counts, every index checked).
2. `pipeline.prepare` copies it and makes only these repairs, each listed in `QualityReport.repairs`: merge duplicate vertices, drop zero-area and duplicate triangles, drop unused vertices, re-orient normals when winding is inconsistent or inward, scale so the longest side equals the requested millimetres, centre on X/Y and place on Z = 0. Holes are **not** filled; an open mesh fails.
3. `pipeline.gate_checks`, gate `print-strict-1`: fail-level `HAS_TRIANGLES`, `FINITE_COORDINATES`, `NONZERO_SIZE`, `DIMENSIONS` (±0.5 %), `NO_DEGENERATE_FACES`, `WATERTIGHT`, `CONSISTENT_WINDING`, `TRIANGLE_LIMIT` (2 M); warn-level `SINGLE_SHELL`.
4. Export binary STL with trimesh, then `stl_check.read_binary_stl` (pure `struct`, shares no code with the writer) reopens it: `STL_SIZE_LIMIT` (200 MB) and `STL_REOPEN` (same triangle count, all finite, no zero-area triangles, bounds within 0.001 mm).
5. Only after every fail-level check passes: write the GLB preview, upload both, report. Otherwise nothing is uploaded and the job fails with `PRINT_GATE_FAILED`.

Not yet: wall thickness, overhangs, printer bed limits (D-20), hole filling, decimation, the derived-version chain beyond raw → print (Phase 7).
