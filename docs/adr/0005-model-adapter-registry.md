# ADR-0005: Versioned model adapter contract and engine registry
- Status: Proposed
## Decision
Each engine implements `validate_capabilities, estimate_resources, generate, normalize_output, report_metadata` (AI_ENGINE_REGISTRY.md). Registry rows declare capabilities, licence and territory status, capability_status (verified/experimental/unsupported) and `is_mock`. The router filters on these. Entries start disabled and admins enable them with audit.
## Rules
Adapters reject inputs they cannot genuinely use. Mocks are `mock-*`, flagged, and refused by production config.
## Consequences
Adding a model means writing a new adapter and registry row, and never touching job or API code.
