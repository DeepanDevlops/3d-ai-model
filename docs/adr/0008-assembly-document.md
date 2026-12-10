# ADR-0008: Multi-part assembly document
- Status: Proposed
## Decision
A versioned JSON document following PB §3.3 with an added `label_source` (ai_segmentation | geometric_split | user) and `confidence`. Revisions are append-only, so the raw output is never modified. The schema lives in packages/contracts from Phase 1, even though the editor arrives in Phase 8.
## Consequences
Geometric splits (connected components) are never presented as semantic parts.
