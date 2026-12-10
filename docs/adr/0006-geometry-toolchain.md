# ADR-0006: Geometry toolchain — trimesh first
- Status: Proposed
## Decision
trimesh (MIT, verified on 2026-12-10 to provide STL/GLB I/O, watertight checks and component split) is the base library for parsing, analysis, validation and export. PyMeshLab (GPL-3.0) and Blender (GPL) are evaluated in Phase 7 for remesh, decimation and retopology, subject to licence sign-off and an arm64 install test.
## Consequences
Phase 4B can build the basic print gate on trimesh alone. An independent second parser for export reopen-validation is chosen in Phase 4B (e.g. numpy-stl, to be verified).
