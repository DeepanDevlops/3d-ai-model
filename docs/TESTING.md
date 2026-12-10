# Testing Strategy

## Layers and tools (tools confirmed and pinned in Phase 1)
| Layer | Planned tooling | Notes |
|---|---|---|
| Python unit/integration | pytest | Real PostgreSQL in Docker for DB tests (no SQLite substitution for constraint tests) |
| Python lint/format/types | ruff, mypy (strict on new modules) | |
| TS unit/component | Vitest + Testing Library | |
| TS lint/types | ESLint, `tsc --noEmit` | |
| API contract | OpenAPI generated from FastAPI and diffed in CI. Schema tests on contracts. | |
| E2E | Playwright | From Phase 4B (mock slice) |
| Geometry | pytest with small committed fixture meshes (clean, open, non-manifold, degenerate, multi-component) | |
| Load | Phase 11 tool chosen then | |

## Mandatory test themes (PRD §15.1, MP §10)
Every job state transition, tenant authorization (A cannot read/modify/infer B), upload validation, idempotency, STL quality gate, lease recovery, retries/DLQ, adapter contract and failure modes (OOM, timeout, corrupt output), export reopen-validation.

## Regression rule
Each phase runs the full suite from all previous phases before and after changes. From Phase 1 on there is one entry point, `scripts/verify.sh` (lint, type checks, unit, integration, e2e where present). Phase 0 has `scripts/verify_phase0.sh`.

## AI benchmark methodology (BEN-01…04)
Versioned dataset outside git with a rights record per image. Each run records model, checkpoint hash, hardware, settings, time, peak memory, geometry results and reviewer notes. No scores are invented, and nothing is called production-ready from one sample.

## Phase 0 verification
`scripts/verify_phase0.sh` checks:
1. All required docs exist and are non-empty.
2. Every requirement ID in `PRODUCT_REQUIREMENTS.md` appears in `REQUIREMENT_TRACEABILITY.md`.
3. Every ADR referenced in docs exists.
4. Every D-xx referenced exists in `DECISIONS.md`.
5. Terminology: the six purpose profiles, four structure modes and the job-state names are spelled identically across docs.
6. No `docs/ADR` vs `docs/adr` duplication.
7. No secrets, `.env` files or model weights in the tree.
