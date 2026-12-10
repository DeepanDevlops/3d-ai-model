# ADR-0007: Asset formats
- Status: Proposed
## Decision
Internal truth is the scene/assembly JSON plus per-part mesh assets (raw mesh kept in the model's native output, e.g. GLB/OBJ). Preview uses GLB/glTF. User export for the MVP is binary STL in mm (single, or per-part plus manifest). GLB/glTF user export and 3MF are later and must be validated before they are offered.
## Consequences
STL never carries hierarchy, names or materials, and the UI says so.
