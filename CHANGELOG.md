# Changelog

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
