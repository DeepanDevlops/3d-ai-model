# Implementation Plan

Phase order follows the Playbook (D-01), with one insertion, Phase 4B (D-07, approved 2026-12-11). A phase starts only after the previous one has a PASS report and the user has approved it.

| Phase | Name | Scope summary | Exit gate (abridged) | PRD phase equivalent |
|---|---|---|---|---|
| 0 | Architecture lock | Docs, ADRs, traceability, verification script | Docs consistent; PASS report; **user approval** | 0 (minus GPU run, D-02) |
| 1 | Monorepo skeleton | apps/web, apps/api, workers/inference, workers/geometry, packages/contracts, infra/docker, CI, health endpoints, structured logging, mock adapters (dev-only) | Clean-checkout start; lint, types and tests green; no secrets tracked. **PASS (Phase 1 report)** | part of 1 |
| 2 | Identity, workspaces, projects | Auth, roles, projects, audit, migrations | Tenant isolation proven, including the existence-inference check. **PASS (Phase 2 report)** | 1 |
| 3 | Upload and input intelligence | Upload auth, validation, QA, view labels, review UI | All bad-input fixtures handled; signed URL expiry tested. **PASS (Phase 3 report)** | 1 |
| 4 | Purpose profiles and engine registry | Profiles, structures, registry, router, admin registry with audit | Table-driven routing tests; never routes disabled/unapproved. **PASS (Phase 4 report)** | — |
| **5** | **First real single-view adapter: TRELLIS** (**code done; GPU gate pending**, see `phase-reports/PHASE_5_REPORT.md`) | Geometry-only TRELLIS adapter, licence guard, pinned revisions, provenance, failure codes, benchmark kit | Real GPU run with measured VRAM/latency, `MODEL_EVALUATION.md` filled in | — |
| **4B** | **Job orchestration and mock vertical slice** (**PASS**, see `phase-reports/PHASE_4B_REPORT.md`) | State machine, leases, retries, DLQ, idempotency, mock adapter, sample-mesh geometry, basic print checks, preview, STL download | PRD §17.1 acceptance test passes without a GPU | 2 |
| 5 | First real single-view adapter | One licensed model: **TRELLIS-image-large** (ADR-0011), separate env, metadata capture | Repeatability, failure modes, MODEL_EVALUATION report. **Entry: approved free-GPU spike (D-02).** | 3 |
| 6 | True multi-view | Genuine multi-view adapter. TRELLIS multi-image is experimental only (ADR-0009 update), so the candidate is to be decided before Phase 6 | Multi-view behaviour demonstrated vs single-view baseline | 3 |
| 7 | Geometry conditioning | Versioned stages, presets, tolerances | Fixture and benchmark geometry tests | 4 |
| 8 | Semantic parts and assembly editor | Scene revisions, part tree, structures | Hierarchy persistence and edit tests | — |
| 9 | Purpose validation and export | Per-profile validators, multi-part STL plus manifest, GLB | Independent parser reopen; slicer check | 4 |
| 10 | Result studio and E2E | Complete UI journey, responsive, accessible | Full E2E (mock and real) | 2/5 |
| 11 | SaaS readiness | Quotas, ledger, rate limits, monitoring, backup/restore, legal checklist | Beta readiness report | 5 |
| 12 | AWS scale-out | Only after beta metrics; **paid, needs approval** | Cloud benchmark parity, cost controls | 7 |
| — | Billing | Not in PB. Separate approved phase after provider validation (D-11). | — | 6 |

## Phase 1 proposed file layout
```
apps/web/            Next.js + TS (admin as route, D-12)
apps/api/            FastAPI modular monolith (src/image2mesh_api/modules/<module>/)
workers/inference/   adapters/mock_*, adapter contract, worker loop
workers/geometry/    trimesh pipeline skeleton
packages/contracts/  JSON Schemas + generated OpenAPI + generated TS/Py types
infra/docker/        compose.yaml (postgres, redis), Dockerfiles
infra/aws/           README only
tests/fixtures/ tests/benchmark/ tests/e2e/
scripts/verify.sh
.github/workflows/ci.yml
.env.example  CHANGELOG.md
```
