# Phase 4B Report — Job orchestration and mock vertical slice

Date: 2026-12-11. Scope: D-07 (approved by the user 2026-12-11): state machine, leases, retries, DLQ, idempotency, mock inference, sample-mesh geometry, basic print checks, preview, STL download, and the PRD §17.1 acceptance test without a GPU. No model weights, paid services or licence-relevant changes. One approved dependency: `three` 0.187.0 + `@types/three` 0.187.0 (MIT, D-53).

## Plan (as executed)
1. Baseline: `bash scripts/verify.sh` → **VERIFY: PASS** before any change.
2. Decisions: queue (D-50, resolves D-25), worker API auth (D-49), job rules (D-51), print gate and independent STL reader (D-52), viewer dependency (D-53).
3. Contracts 0.4.0, `jobs` module, migration `0004`, internal worker API, sweeper.
4. Worker job loop (`packages/common/job_client.py`), inference and geometry handlers, print pipeline.
5. Web job panel and three.js viewer.
6. Tests, docs, traceability, changelog, this report.

## Files
| Area | Files |
|---|---|
| Contracts (0.4.0) | `packages/contracts/src/image2mesh_contracts/jobs.py` (new), `__init__.py`; schemas `job_claim`, `job_claim_request`, `job_complete`, `job_dispatch`, `job_fail`, `quality_report` (new); OpenAPI regenerated |
| Jobs module | `apps/api/src/image2mesh_api/modules/jobs/{models,state,service,dispatch,deps,schemas,router,sweeper,validate}.py` (new); migration `0004_jobs_and_job_outputs.py` (new, hand-reviewed: append-only trigger, unique event sequence, asset CHECKs) |
| Other API | `assets/{models,service,router}.py` (job output kinds, `store_job_artifact`), `projects/service.py` (`is_deleted`), `routing/service.py` (`decision_json`), `config.py` (job settings, worker tokens), `main.py` (dispatcher, routers), `maintenance.py` (`sweep-jobs`), `models_registry.py` |
| Workers | `packages/common/.../{job_client,dev_credentials}.py` (new), `worker_runtime.py`; `workers/inference/.../jobs.py` (new), `main.py`, `adapters/base.py` (unlabelled single image); `workers/geometry/.../{jobs,objfile,pipeline,stl_check}.py` (new), `main.py` |
| Web | `src/lib/jobs.ts` + test, `components/JobPanel.tsx`, `components/MeshViewer.tsx` (new); `lib/api.ts` (headers), `app/projects/[id]/page.tsx`, `RoutePreview.tsx`; `package.json` / lock |
| Tests | `apps/api/tests/test_job_state.py`, `test_jobs_integration.py`, `packages/common/tests/test_job_client.py`, `workers/geometry/tests/test_pipeline.py` (new); `test_tenant_isolation_integration.py`, `test_migrations_integration.py`, `conftest.py`, `workers/inference/tests/test_mock_adapter.py` |
| Scripts | `scripts/dev.sh` (`sweeper`), `scripts/verify.sh` (sweeper + internal URL in smoke), `scripts/smoke_auth.py` (mock job over real processes), `scripts/export_schemas.py`; `.env.example` |
| Docs | `DECISIONS.md` (D-07 approved, D-25 resolved, D-49–D-53), `API.md`, `DATABASE.md`, `SECURITY.md`, `GEOMETRY_PROCESSING.md`, `DEVELOPMENT_SETUP.md`, `IMPLEMENTATION_PLAN.md`, `REQUIREMENT_TRACEABILITY.md`, `CHANGELOG.md`, `CLAUDE.md` |

## PRD §17.1 acceptance test
| Step | Where it is proven | Result |
|---|---|---|
| Create user and workspace | every integration test; smoke (real processes) | PASS |
| Project + labelled image upload | `test_jobs_integration.py`, smoke | PASS (1 image; 4-image multi-view upload proven in Phase 3 tests, but no engine accepts multi-view yet, so a 4-image *job* routes `UNSUPPORTED`) |
| Reject an invalid file with a reason | Phase 3 `test_inputs_integration.py` (unchanged, still green) | PASS |
| Preflight warnings | Phase 3 tests; job route warnings stored and shown | PASS |
| Submit a job, refresh, state still correct | `test_mock_vertical_slice` (fresh read after submit; web panel reloads the latest job from the server) | PASS |
| Worker crash → lease recovery → retry | `test_worker_crash_is_recovered_by_the_sweeper`: claim then no heartbeat, lease expires, sweeper requeues, revived worker gets `LEASE_LOST`, job then SUCCEEDS | PASS |
| Mock geometry pipeline and 3D viewer | real worker code in-process (integration) and as separate processes (smoke); GLB served and starts with `glTF`; `MeshViewer` builds | PASS for pipeline and GLB; **viewer rendering not checked in a real browser** (see limits) |
| Download STL, reopen, checks pass | signed link without cookie → independent reader: 12 triangles, finite, 50×50×50 mm (integration); 12 triangles at the right size (smoke) | PASS |
| Second user cannot access project, asset, job or download link | tenant suite: 6 job routes × 3 project states, identical 404s; signed links only from an authorized result read; worker routes refuse sessions | PASS |
| Delete project → deletion queued and auditable | `test_deleted_project_cancels_its_jobs`: 202, job 404, sweeper cancels with `PROJECT_DELETED`; assets marked for purge and audited (Phase 3 mechanism) | PASS |

## Final verification (real output, `bash scripts/verify.sh`)
```
349 passed, 209 deselected in 3.38s          (Python unit)
 Test Files  5 passed (5)
      Tests  28 passed (28)                  (web)
209 passed, 349 deselected in 159.81s        (Python integration)
engine catalogue synced: engines_registered=2 engines_changed=0 engines_retired=0
auth smoke ok: register, email link, login, project create/read, CSRF refusal, signed upload + preflight + download + confirm, mock job to a printable STL, logout
web page renders live status from the API
production correctly refuses mock adapter
PASS  Phase 0 documentation gate
PASS  Python format (ruff)
PASS  Python lint (ruff)
PASS  Python types (mypy --strict)
PASS  Contracts and OpenAPI drift
PASS  Python unit tests
PASS  Web lint (eslint)
PASS  Web types (tsc)
PASS  Web unit tests (vitest)
PASS  Repository hygiene
PASS  Start PostgreSQL + Redis (compose)
PASS  Python integration tests
PASS  Web production build
PASS  Smoke: API + workers + web start independently
VERIFY: PASS
```
Before Phase 4B: 203 unit, 177 integration, 23 web tests. Now: 349 unit, 209 integration, 28 web.

The first full run after implementation failed once: `test_migrations_integration` did not list the three new tables. Added them; the re-run above passed. Migration `0004` was also checked by hand: upgrade, downgrade to `0003`, upgrade again, `alembic check` reports no drift.

## Known limits (honest)
- The engine is the development mock: it returns a cube for any image. This proves the pipeline, not reconstruction. The UI and result notes say so.
- The three.js viewer was type-checked, linted and built. Checked in a real browser on 2026-12-11, after Phase 4B: the mock job's GLB rendered and the console showed no errors.
- No usage ledger or quotas (FR-015, JOB-09: Phase 11). Wall thickness, overhangs and bed limits are not checked (D-20).
- Worker tokens are shared per worker kind; per-worker identities or mTLS are a deployment item (Phase 11). The sweeper is a separate process; if it is not running, crashed jobs are only recovered when another worker claims them.
- Retry, lease and limit numbers are initial values (D-51).

## Verdict
**PASS.** Phase 5 (real TRELLIS adapter on a remote GPU) has not been started and needs your approval.
