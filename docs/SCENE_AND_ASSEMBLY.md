# Scene and Assembly (planned — Phase 8, schema fixed early)

## Why
STL cannot hold names, hierarchy, transforms or materials. The internal **scene document** (JSON) plus per-part mesh assets is the source of truth. GLB/glTF is the preview and interchange rendering of it (ADR-0007, ADR-0008).

## Assembly document (PB §3.3)
```
assembly_id, source_job_id, revision, coordinate_system, units ("mm" for print)
parts[]: part_id, name, semantic_label, label_source ∈ {ai_segmentation, geometric_split, user},
         confidence?, mesh_asset_id, local_transform {position, rotation(quat), scale},
         parent_part_id, material_slot?, editable, print_as_separate, connector_refs[]
connectors[]: connector_id, type ∈ {peg_socket, magnet, screw, hinge, custom},
              part_a_id, part_b_id, transform_a, transform_b, clearance_mm?, validation_status
assembly_checks[]: overlap | gap | alignment | printability | fit
```
`label_source` exists to meet POL-07: an AI segmentation suggestion, a deterministic connected-component split and a user edit are always distinguishable.

## Structure modes
SINGLE_MESH, SEPARATE_PARTS, HYBRID_ASSEMBLY in Phase 8. ARTICULATED_ASSEMBLY is later and stays *unsupported* until joints are implemented.

## Rules
- Revisions are append-only. The raw model output is never modified.
- Reparenting keeps world transforms (ASM-03).
- Connector tolerances are never auto-designed without a printer/material profile (ASM-04).
