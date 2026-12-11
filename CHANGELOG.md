# Changelog

## [Phase 5, in progress] — 2026-12-11
### Added
- TRELLIS-image-large adapter, geometry only (D-54): `adapters/trellis.py` (pure Python, fake-runtime tested) and `adapters/trellis_runtime.py` (GPU host only: pinned code commit, pinned HF revision, checkpoint hash, licence guard against nvdiffrast, diffoctreerast and diff-gaussian-rasterization).
- Failure codes `GPU_OUT_OF_MEMORY`, `GPU_UNAVAILABLE`, `RAW_OUTPUT_INVALID`; fixed per-job seed so retries reproduce.
- Contracts 0.5.0: `ProvenanceBody` gains licence, revisions, checkpoint hash, seed, runtime, VRAM peak, input and raw-output hashes. The API cross-checks inputs and raw-output hash (`PROVENANCE_MISMATCH`) and stores provenance on the job (migration `0005`); `GET /jobs/{id}/result` returns it.
- GPU spike kit `workers/inference/gpu/` (setup script, README) and `python -m image2mesh_inference.benchmark`.
- Preview quality settings: `--quality standard|high|max` (TRELLIS sampling steps: default, 25, 50) and `--seeds` (several attempts compared side by side); the steps used are recorded. The app worker keeps the checkpoint default.
- Free-GPU development preview: `trellis_colab.ipynb` (Colab T4) and `preview.py` (raw and print-ready mesh side by side in `viewer.html`). The web app's 3D viewer has now been checked in a real browser.
- `docs/MODEL_EVALUATION.md` (licence review; measurements pending).
### Changed
- `trellis-image-large` is now `implemented=true`, `output_types=("mesh",)`, version = pinned checkpoint revision. It stays disabled, `experimental` and `pending_legal`.

## [Phase 4B] — 2026-12-11
### Added
- Contracts 0.4.0 (`jobs.py`): `JobStatus`, `WorkStage`, `JobDispatch` and `queue_name`, the internal API bodies (`ClaimRequest`, `Claim`, `LeaseBody`, `ProgressBody`, `CompleteBody`, `FailBody`, `ProvenanceBody`), `QualityCheck` and `QualityReport`; six new JSON Schemas.
- `jobs` module: `jobs`, append-only `job_events` and `quality_reports` tables; `assets.job_id` and kinds `raw_mesh`, `print_stl`, `preview_glb` (migration `0004`). State machine as data (`jobs/state.py`), idempotent create that re-runs the router and snapshots the confirmed inputs, cancel, retry, result with signed links, leases, retries with backoff and jitter, dead-letter queue, per-workspace limit, sweeper (`maintenance sweep-jobs [--loop]`, `bash scripts/dev.sh sweeper`) (D-50, D-51).
- User API: `POST/GET /api/v1/projects/{id}/jobs`, `GET /api/v1/jobs/{id}`, `POST .../cancel`, `POST .../retry`, `GET .../result`. Admin API: `GET /api/v1/admin/jobs/dead-letter`, `POST /api/v1/admin/jobs/{id}/retry`. Internal worker API `/internal/v1/jobs/{id}/claim|heartbeat|progress|artifacts/{name}|complete|fail` with per-worker-kind tokens and lease tokens (D-49).
- `packages/common`: `job_client` (stdlib HTTP client, claim → lease keeper → handler → complete/fail, Redis list consumer) and `dev_credentials`.
- Inference worker: takes jobs, downloads and hash-checks inputs, runs the adapter, stores the raw mesh as OBJ, reports provenance.
- Geometry worker: OBJ reader, print pipeline (recorded repairs on a copy, mm scaling, strict gate `print-strict-1`), binary STL + GLB export, independent `struct` STL reader for the reopen check (D-52).
- Web: job panel (start, live persisted status and history, cancel, retry, quality checks, repairs, STL download) and a three.js GLB viewer. New dependencies `three` 0.187.0 and `@types/three` 0.187.0 (MIT, approved, D-53).
- Tests: state-machine pair tests, pipeline/STL/OBJ tests, job-client tests, 13 job integration tests (vertical slice, worker crash and lease recovery, DLQ, failed print gate, cancel, deleted project, lost dispatch, limits, worker auth, leases, append-only history), tenant suite extended, smoke runs a mock job through real worker processes to a reopened STL.
### Changed
- D-07 approved; D-25 resolved by D-50. `create_app` accepts a `dispatcher`. Asset downloads name STLs `image2mesh-<job>.stl` and serve them as attachments. The route preview text points to the job panel. `.env.example` documents the worker tokens and `API_INTERNAL_URL`.

## [Phase 4] — 2026-12-11
### Added
- Contracts 0.3.0: `Purpose` (6) and `Structure` (4) enums; `EngineSpec` and `ENGINE_CATALOG` (`mock-cube`, `trellis-image-large` as a disabled, unimplemented candidate); `WorkerHeartbeat.gpu_vram_gb`; schema `engine_spec`.
- `engine_registry` module: `engines` table (migration `0003`) with DB CHECK constraints for the enable rules; catalogue sync (`python -m image2mesh_api.maintenance sync-engines`, run by `bash scripts/dev.sh migrate` and the smoke test); platform-admin API `GET/PATCH /api/v1/admin/engines[/{model_id}]` with optimistic locking and audit (D-45).
- Platform admins: `users.is_platform_admin`, granted only by `python -m image2mesh_api.admin_cli grant|revoke|list` (D-43).
- `routing` module: purpose/structure profiles with honest availability (D-44), pure router with outcomes ROUTED / NEED_MORE_INPUT / UNSUPPORTED / UNAVAILABLE (D-46), `GET /api/v1/routing/profiles`, `POST /api/v1/projects/{id}/routing/preview` (preview only, D-47).
- Inference worker: `WORKER_GPU_VRAM_GB`, refuses adapters larger than its GPU, advertises VRAM in heartbeats (D-48). The mock adapter's metadata now comes from the shared catalogue.
- Web: purpose/structure selector with route explanation on the project page.
- Tests: 71 router tests (table-driven + randomised invariant sweep), 37 registry/admin/preview integration tests, catalogue/worker consistency and VRAM tests, tenant suite extended (routing preview, admin-route classification), web routing helper tests. Decisions D-43 to D-48.
### Changed
- `DependencyProbes` gains `inference_workers()`.
- Standalone commands (`maintenance`, `admin_cli`) load every table model so cross-module foreign keys resolve.

## [Phase 3] — 2026-12-10
### Added
- Secure image upload: signed single-use PUT URLs, quarantine, size checks; local `ObjectStore` with server-generated keys (D-35).
- `packages/imaging` (Pillow 12.3, numpy 2.2): magic-byte sniffing, decompression-bomb guard, EXIF orientation, metadata stripping, normalized PNG and WebP thumbnail, heuristic QA (resolution, blur, exposure, subject occupancy/crop, transparency, background complexity) and fingerprints. Runs in an isolated subprocess with resource limits (D-36).
- `SubjectAnalyzer` interface returning `UNKNOWN` when no classifier is installed.
- Input API: uploads, complete, inputs summary with keyed findings, view roles, remove, confirm (advisory overrides only); cross-view checks (near-identical, mirrored, different object); signed downloads.
- Migration `0002`: `uploads`, `assets`, `input_images`, `input_sets`.
- File purge on image removal and project deletion; `python -m image2mesh_api.maintenance cleanup` (`bash scripts/dev.sh cleanup`).
- Minimal web UI: sign in/register, verify email, projects, input review (D-42).
- Synthetic image fixtures with generator; contract schemas `image_analysis`, `image_rejection` (contracts 0.2.0).
- Tests: preflight fixtures, inputs integration, extended tenant suite with signed-route checks, storage and cross-view units, web logic tests. Smoke now uploads, downloads and confirms. Decisions D-35 to D-42. `docs/INPUT_GUIDE.md`.
### Changed
- Project deletion now purges stored files (D-31 → D-41).
- CORS allows PUT; `.env.example` allows `http://127.0.0.1:3000` as an origin and adds storage settings.
- The API refuses to start in production with the development signing key.

## [Phase 2] — 2026-12-10
### Added
- Database layer (SQLAlchemy 2.0.59, Alembic 1.20.1) and migration `0001`: users, sessions, email tokens, workspaces, members, invitations, projects, append-only audit events.
- Auth API: register, email verification (and resend), login/logout, me, session list/revoke, password reset, password change. argon2id hashing (argon2-cffi 25.1.0).
- Workspaces with owner/admin/member roles, permission table, email invitations, role changes and member removal.
- Projects: create, list (cursor pagination), read, rename, archive/restore, delete (soft, audited).
- CSRF origin guard, Redis rate limits on auth endpoints (fail closed), development mail sink.
- Tests: tenant isolation suite with route coverage, auth, roles and projects, migration round trip, security units. Smoke test now migrates a fresh DB and runs a real auth flow.
- `scripts/dev.sh migrate`, `scripts/smoke_auth.py`. Decisions D-26 to D-34.
### Changed
- The API refuses to start with `APP_ENV=production` until a mail provider is configured (D-30).
- Architecture test enforces module public surfaces.
### Fixed
- Dev mail sink used quoted-printable encoding, which split long one-time links; now 8bit.
- `*.egg-info/` build metadata was tracked by git; now ignored and removed from the index.

## [Phase 1] — 2026-12-10
### Added
- Monorepo skeleton: `apps/api` (FastAPI), `apps/web` (Next.js 16.5), `workers/inference`, `workers/geometry`, `packages/contracts`, `packages/common`, `infra/docker` (PostgreSQL 18, Redis 8), `infra/aws` (placeholder).
- Health endpoints `/api/v1/health/live` and `/ready`, uniform error envelope, request ids, JSON logging.
- Worker heartbeats via Redis. Readiness reports worker liveness.
- Adapter contract plus `mock-cube` development adapter (refused in production).
- Read-only mesh inspection on trimesh.
- Contract JSON Schemas and OpenAPI export with drift checks.
- `scripts/dev-setup.sh`, `scripts/dev.sh`, `scripts/verify.sh`, CI workflow, `.env.example`.
- Architecture boundary test. Decisions D-22 to D-25.
### Changed
- Phase 0 gate scans only files git would track.

## [Phase 0 decisions] — 2026-12-10
- ADR-0002 FastAPI accepted.
- ADR-0011 added: Microsoft TRELLIS (`TRELLIS-image-large`) is the primary model. Registry, plan, ADR-0009, D-17 and D-21 updated.

## [Phase 0] — 2026-12-10
### Added
- Git repository (`main`).
- `CLAUDE.md`, `README.md`, `.gitignore`.
- Consolidated requirements with stable IDs, architecture baseline, contradiction log (D-01…D-20), ADRs 0001–0010, traceability matrix, implementation plan (adds proposed Phase 4B), API/DB/engine/pipeline/geometry/scene/security/testing/deployment/setup/troubleshooting docs.
- `scripts/verify_phase0.sh` documentation gate.
- Phase 0 report.
### Not added
- No application code, dependencies, containers or model weights.
