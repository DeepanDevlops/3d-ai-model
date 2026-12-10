# Testing Strategy

## One entry point
```bash
bash scripts/verify.sh
```
Use `--no-integration` to skip Docker. Every phase runs it before and after its changes (regression rule), and CI runs the same script (`.github/workflows/ci.yml`).

| Step | Command (inside verify.sh) | Since |
|---|---|---|
| Phase 0 documentation gate | `bash scripts/verify_phase0.sh` | 0 |
| Python format / lint | `ruff format --check .` / `ruff check .` | 1 |
| Python types | `mypy` strict on all sources **and tests** | 1 |
| Contract drift | `scripts/export_schemas.py --check`, `scripts/export_openapi.py --check` | 1 |
| Python unit | `pytest -m "not integration"` | 1 |
| Web lint / types / unit | `eslint .`, `tsc --noEmit`, `vitest run` | 1 |
| Repository hygiene | no env files, keys, weights, meshes outside fixtures, or files over 5 MB would be committed | 1 |
| Integration | `pytest -m integration` against compose PostgreSQL and Redis | 1 |
| Web build | `next build` | 1 |
| Tenant isolation | `apps/api/tests/test_tenant_isolation_integration.py` (part of integration) | 2 |
| Migrations | `apps/api/tests/test_migrations_integration.py`: empty→head, no drift, →base, →head | 2 |
| Smoke | Loads `.env.example`. Migrates a fresh database with `alembic upgrade head` and runs `scripts/smoke_auth.py` (register, email link from the dev mail sink, login, project, CSRF refusal, logout). Starts API, both workers and web as separate processes. Checks readiness sees both workers, the page renders live status, workers' `--check` passes, production refuses mocks, and all ports are released afterwards. | 1 |

## Tools (pinned in Phase 1)
| Layer | Tool |
|---|---|
| Python tests | pytest 9.2 (`--import-mode=importlib`, `RuntimeWarning` treated as error) |
| Python lint/format/types | ruff 0.17, mypy 2.4 strict + pydantic plugin |
| API test client | Starlette TestClient on httpx2 |
| Web | Vitest 5.1 + Testing Library 16.3 + jsdom 29.1, ESLint 10 + eslint-config-next 16.5, TypeScript 6.0 |
| Module boundaries | `tests/architecture/test_boundaries.py` (AST import scan; no extra dependency) |
| E2E | Playwright from Phase 4B (first user journey) |

## Test layout
- `packages/*/tests`, `apps/api/tests`, `workers/*/tests`: unit tests, plus `*_integration.py` marked `integration`.
- `apps/web/src/**/*.test.ts(x)`: web unit and component tests.
- API integration tests run in their own database (`image2mesh_test`), migrated once per session and truncated before each test, with Redis DB 15 flushed. Helpers: `apps/api/tests/apiclient.py` (users with separate cookie jars, in-memory mailer) and `dbtools.py`.
- `tests/architecture`: cross-package rules. `tests/fixtures`: small committed fixtures. `tests/benchmark`, `tests/e2e`: later phases.

## Mandatory test themes (PRD §15.1, MP §10)
Every job state transition, tenant authorization (A cannot read, modify or infer B), upload validation, idempotency, STL quality gate, lease recovery, retries/DLQ, adapter contract and failure modes, export reopen-validation. Each is added in the phase that builds the feature.

## AI benchmark methodology (BEN-01…04)
A versioned dataset kept outside git, with a rights record per image. Each run records model, checkpoint hash, hardware, settings, time, peak memory, geometry results and reviewer notes. No scores are invented, and nothing is called production-ready from one sample.
