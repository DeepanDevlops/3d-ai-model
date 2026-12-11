# Image2Mesh AI — Engineering Rules for Claude Code

## Current state
- **Phase 5 (TRELLIS adapter) was approved 2026-12-11. The code is in; its gate (a real GPU run) is pending. See `docs/phase-reports/PHASE_5_REPORT.md`.** TRELLIS is integrated geometry-only (D-54): never install or import nvdiffrast, diffoctreerast or diff-gaussian-rasterization. Do not start Phase 6 until the user approves it.
- The API has auth, workspaces, projects, audit, signed uploads, sandboxed image preflight, view roles, input confirmation, an engine registry with audited platform-admin edits, a route preview, and jobs: state machine, leases, retries, DLQ, sweeper, mock inference, print gate, STL + GLB preview (D-49..D-53). Minimal web UI (D-42) with a three.js viewer. No real AI model yet.
- Job status changes only through `jobs/state.py` + `service._move` (event row in the same transaction). Workers talk to `/internal/v1/jobs/...` with a worker token and a lease token; never give them DB access.
- Engine facts that come from adapter code live in `packages/contracts` `ENGINE_CATALOG` (one source for worker and API). `bash scripts/dev.sh migrate` syncs it; engines start disabled. Platform admins are granted only by `python -m image2mesh_api.admin_cli` (D-43).
- Untrusted images are decoded only in the `image2mesh_imaging.sandbox` subprocess (D-36); never decode them in the API process. Storage keys are server-generated only (D-35).
- The sources of truth are `Image2Mesh_AI_PRD_Architecture_v1.docx` (PRD), `Image2Mesh_AI_Phased_Implementation_Playbook_v1_1.docx` (Playbook) and `master_prompt.txt`. Where they conflict, follow the resolutions in `docs/DECISIONS.md`.

## Product goal
A multi-tenant image-to-3D SaaS that takes 1–4 labelled reference images and produces validated 3D assets. The MVP focuses on printable binary STL. A structured internal scene (GLB/glTF) preserves part hierarchy. Further purpose profiles (gaming, web, animation, AR/VR, general editable) come later and must be clearly marked *planned*, *experimental* or *unsupported* until they are verified.

## Stack (backend accepted in ADR-0002; primary model in ADR-0011)
- Web: Next.js + TypeScript, Three.js / React Three Fiber viewer.
- Control plane: Python FastAPI **modular monolith** (accepted).
- Primary reconstruction model: Microsoft TRELLIS (`TRELLIS-image-large`, accepted). Runs only on a remote NVIDIA GPU with at least 16 GB; never locally.
- Workers: separate Python processes for **inference** (GPU, remote) and **geometry** (CPU).
- PostgreSQL is the source of truth. Redis handles dispatch and cache only. Object storage goes behind an abstraction (local filesystem in dev, S3-compatible later).
- Docker Compose for local dependencies. GitHub Actions for CI.
- Exact library versions are verified and pinned in Phase 1. Do not guess package names or versions.

## Module boundaries (control plane)
`identity`, `workspaces`, `projects`, `assets`, `input_qa`, `engine_registry`, `routing`, `jobs`, `scenes`, `exports`, `usage`, `admin`, `audit`. Modules talk through service interfaces only. No circular imports. Workers never import control-plane internals. They communicate only through `packages/contracts` (job messages and artifact manifests).

## Non-negotiable rules
- Never promise 100% reconstruction accuracy. Report uncertainty and quality checks.
- Never run inference or heavy geometry inside an HTTP handler.
- Every job is asynchronous, idempotent, tenant-scoped, leased and observable. Persist every state transition in PostgreSQL.
- Authorize every request on the backend. User A must not be able to read *or infer the existence of* User B's resources.
- Model integrations go behind the versioned adapter contract (ADR-0005). Never claim multi-view for a single-view checkpoint. Never loop a single-view model over several views and call it multi-view.
- Mock adapters exist only for tests and local development. Their id is `mock-*`, they are flagged `is_mock=true`, and they can never be enabled in production config.
- Preserve the raw model output. Every geometry operation creates a new derived version.
- STL is geometry only. Never imply it carries names, colours, materials or hierarchy.
- Never silently export a mesh that fails the strict print gate.
- No fake progress percentages, fake statuses or fabricated quality scores.
- Do not add paid infrastructure, model weights, new dependencies or licence-relevant changes without approval. Never commit secrets, `.env`, customer images, model weights or large generated meshes.
- Do not use `any`, unchecked casts or `# type: ignore` without a written reason on the same line.

## Workflow per phase
1. Inspect the repo and run the previous regression suite (`scripts/verify.sh` from Phase 1 on; `scripts/verify_phase0.sh` now).
2. Write a plan and a file list. Implement only that phase.
3. Run lint, type checks, unit, integration and e2e tests as applicable.
4. Update docs, `docs/REQUIREMENT_TRACEABILITY.md` and `CHANGELOG.md`.
5. Write `docs/phase-reports/PHASE_<N>_REPORT.md` with real command output and an explicit PASS/FAIL.

## Commands
- Setup: `bash scripts/dev-setup.sh`
- Run a service: `bash scripts/dev.sh deps|api|inference|geometry|web`
- **Regression suite (run before and after every change): `bash scripts/verify.sh`** (`--no-integration` skips Docker)
- Database: `bash scripts/dev.sh migrate`. New tables go in a module's `models.py`, then `alembic revision --autogenerate` (review it by hand). Never edit an applied revision.
- **Any new route that takes a resource id must be added to `apps/api/tests/test_tenant_isolation_integration.py`** (a coverage test enforces this). Authorize through `workspaces.service.require()`; answer 404 for foreign resources.
- Modules use each other only via `service`, `deps`, `roles` and `schemas` (architecture test).
- After changing contracts or API routes: `.venv/bin/python scripts/export_schemas.py && .venv/bin/python scripts/export_openapi.py`
- Workers hold no DB credentials (D-22). Local PostgreSQL is on host port 5433 (D-23).

## Local machine constraints
MacBook Air M1 (arm64) with 8 GB RAM. Large CUDA models cannot run locally. Local work is the control plane, mocks and light geometry. GPU work runs remotely and only for experiments (see `docs/DEPLOYMENT.md`).
