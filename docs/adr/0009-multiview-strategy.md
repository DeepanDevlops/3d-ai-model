# ADR-0009: Multi-view strategy
- Status: Proposed
## Context
Verified 2026-12-10: TRELLIS multi-image is a "tuning-free algorithm" with weaker results. Hunyuan3D-2mv is "finetuned … to support multiview controlled shape generation". TripoSR and TRELLIS.2 are single-image.
## Decision
Multi-view routes only to adapters declaring genuine multi-view input. Hunyuan3D-2mv is the Phase 6 candidate, subject to the licence/territory decision (D-17). TRELLIS multi-image may be registered as `experimental` only. Single-view jobs with extra images are never labelled multi-view.
## Update 2026-12-10 (ADR-0011)
The user chose TRELLIS as the primary model, and Hunyuan is deferred. TRELLIS multi-image is experimental only, so Phase 6 cannot pass its "true multi-view" gate with TRELLIS alone. Options to decide before Phase 6: (a) ship multi-view as *experimental* with TRELLIS and keep Phase 6 marked FAIL/partial, or (b) evaluate another genuinely multi-view model then.

## Consequences
Until Phase 6 passes, multi-view uploads are validated and stored, but generation either uses a single chosen view with a clear warning or returns UNSUPPORTED. The exact behaviour is fixed in Phase 4.
