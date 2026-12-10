# Changelog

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
