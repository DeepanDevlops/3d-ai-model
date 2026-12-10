# Phase 1 Report — Monorepo skeleton and developer environment

Date: 2026-12-10. Approved to start by the user ("Yes, start Phase 1") after Phase 0, with FastAPI (ADR-0002) and Microsoft TRELLIS (ADR-0011) accepted.

## 1. Phase objective
A reproducible local setup with no GPU requirement (Playbook Phase 1). It provides the frontend, API, inference worker, geometry worker, shared contracts, docs and infrastructure folders; Docker Compose for PostgreSQL and Redis; `.env.example`; health endpoints; structured logging; lint, type-check and test commands; CI; and deterministic mock adapters clearly marked development-only.

## 2. Requirements covered
Fully for current scope: SEC-10 (error envelope, no stack traces). Partial foundations (tested): POL-03, POL-04, ENG-01, NFR-03, NFR-07, NFR-08, OPS-01. Still Planned: NFR-09 (app container images). See `docs/REQUIREMENT_TRACEABILITY.md`. **No user-facing product feature exists yet.**

## 3. Files and modules created
| Area | Files |
|---|---|
| Contracts | `packages/contracts/src/image2mesh_contracts/{adapter,errors,health,worker}.py`, `schemas/*.schema.json` (4), `openapi/api-v1.json` |
| Common | `packages/common/src/image2mesh_common/{logging,heartbeat,worker_runtime}.py` |
| API | `apps/api/src/image2mesh_api/{main,config,errors,middleware,health}.py` |
| Inference worker | `workers/inference/src/image2mesh_inference/{main,registry}.py`, `adapters/{base,mock_cube}.py` |
| Geometry worker | `workers/geometry/src/image2mesh_geometry/{main,inspection}.py` |
| Web | `apps/web/` (package.json, lockfile, tsconfig, eslint, vitest, next config, `src/app/{layout,page}.tsx`, `src/components/SystemStatus.tsx`, `src/lib/health.ts`) |
| Tests | 14 Python test files incl. `tests/architecture/test_boundaries.py`; 2 web test files |
| Infra and tooling | `infra/docker/compose.yaml`, `infra/aws/README.md`, `.env.example`, `pyproject.toml` (tool config), `requirements-dev.txt`, `scripts/{dev-setup,dev,verify}.sh`, `scripts/export_{schemas,openapi}.py`, `.github/workflows/ci.yml` |
| Changed | `scripts/verify_phase0.sh` (scan only git-visible files), `.gitignore` (`next-env.d.ts`) |

## 4. Architecture decisions
- **D-22**: workers hold no DB credentials (security requirement over the playbook's "connect to database" wording). Enforced by the architecture test.
- **D-23**: compose PostgreSQL on host port 5433, because this Mac already runs PostgreSQL on 5432. The user's PostgreSQL was not touched.
- **D-24**: TypeScript 6.0.3 (eslint-config-next needs <6.1) and jsdom 29.1.1 (jsdom 30+ needs Node ≥22.22.2).
- **D-25**: queue library deferred to Phase 4B. Phase 1 needs only Redis connectivity.
- Worker liveness uses Redis heartbeat keys with a TTL. Job leases will be in PostgreSQL (ADR-0004).
- Interactive API docs are disabled in production. Dev servers and compose ports bind to 127.0.0.1.

## 5. Dependencies added (all versions checked against PyPI/npm on 2026-12-10)
| Package | Version | Why |
|---|---|---|
| fastapi, uvicorn[standard] | 0.162.5, 0.54.0 | API framework and server (ADR-0002) |
| pydantic, pydantic-settings | 2.14.4, 2.15.0 | Contracts and env-based settings |
| psycopg[binary] | 3.3.10 | PostgreSQL readiness check (ORM and migrations come in Phase 2) |
| redis | 8.1.0 | Heartbeats now, dispatch later |
| trimesh, numpy, scipy | 5.2.4, 2.2.6, 1.15.3 | Geometry toolchain (ADR-0006). scipy is trimesh's graph backend for connected components. |
| pytest, httpx2, ruff, mypy | 9.2.0, 2.14.0, 0.17.6, 2.4.1 | Dev only. httpx2 because Starlette's own TestClient deprecates httpx. |
| next, react, react-dom | 16.5.1, 19.3.1, 19.3.1 | Web app |
| typescript, eslint, eslint-config-next, vitest, @testing-library/{react,dom}, jsdom, @types/* | 6.0.3, 10.16.0, 16.5.1, 5.1.2, 16.3.3/10.4.2, 29.1.1 | Dev only |
| Docker images | postgres:18-alpine (18.7), redis:8-alpine (8.12.2) | Local dependencies, arm64 |
| GitHub Actions | checkout, setup-python, setup-node @v7 | Latest major tags via `git ls-remote` |

No model weights, GPU libraries or paid services were added.

## 6. Commands executed (key ones)
```bash
python3 -m pip index versions <pkg>; npm view <pkg> version|engines|peerDependencies
open -a Docker
python3 -m venv .venv && .venv/bin/pip install -e packages/contracts -e packages/common -e apps/api -e workers/inference -e workers/geometry ...
(cd apps/web && npm install)
docker pull postgres:18-alpine redis:8-alpine
.venv/bin/python scripts/export_schemas.py && .venv/bin/python scripts/export_openapi.py
bash scripts/verify.sh                           # 6 runs while fixing defects, final PASS
# clean checkout: copy only git-visible files to scratch, then:
bash scripts/dev-setup.sh && bash scripts/verify.sh   # PASS
```

## 7. Defects found and fixed during the phase
| Defect | Root cause | Fix |
|---|---|---|
| Geometry tests: "no graph engines available" | trimesh needs networkx or scipy for connectivity | Added scipy |
| **Component counting silently repaired meshes** | trimesh 5.2.4 `split()` builds sub-meshes with repair, which calls `fill_holes` | Count components from face adjacency only. Documented in GEOMETRY_PROCESSING.md. |
| Heartbeat loop could hang a test | Callback ran inside the exception-swallowing `try` | Moved out of the `try`. Timing validated in a `HeartbeatTiming` object. |
| Compose failed: port 5432 in use | User's local PostgreSQL | Host port 5433 (D-23) |
| Integration test helper TypeError | Duplicate keyword argument | Merge dicts |
| Test code not type-checked | mypy only covered sources | Tests added to strict mypy. 2 typing errors fixed. |
| **API crashed with documented `.env.example`** | Shell sourcing strips quotes from JSON list values | Single-quoted values. The smoke test now loads `.env.example` itself. |
| `next start` listened on the LAN address | Next default host | Bound to 127.0.0.1 |
| Phase 0 gate would flag `.venv` `.pth` files | It scanned the whole tree | Scans git-visible files only |
| Leftover `next-server` after a manual check | Wrapper process killed, child kept running | Killed by PID. Smoke test now runs `next` directly and asserts ports are released. |

## 8. Tests executed and actual results (final clean-checkout run)
```
PASS  Phase 0 documentation gate
PASS  Python format (ruff)
PASS  Python lint (ruff)                    All checks passed!
PASS  Python types (mypy --strict)          sources + tests
PASS  Contracts and OpenAPI drift
PASS  Python unit tests                     39 passed
PASS  Web lint (eslint)
PASS  Web types (tsc)
PASS  Web unit tests (vitest)               11 passed (2 files)
PASS  Repository hygiene
PASS  Start PostgreSQL + Redis (compose)
PASS  Python integration tests              6 passed
PASS  Web production build
PASS  Smoke: API + workers + web start independently
VERIFY: PASS
ready response: {"status":"ok","version":"0.1.0","components":[postgres ok, redis ok, worker:inference ok, worker:geometry ok]}
web page renders live status from the API
production correctly refuses mock adapter
```
Clean checkout: 140 git-visible files copied to scratch, with no `.venv`, `node_modules` or `.env`. `dev-setup.sh` took about 32 s. Then a full `verify.sh` passed. Unit tests run with no warnings (`RuntimeWarning` is treated as an error). One third-party deprecation inside FastAPI's telemetry import is filtered by its exact message, with a note.
Regression: the Phase 0 gate passes as step 1 of every run.

## 9. Known defects
None open. Limitations are in §13.

## 10. Security considerations
See `docs/SECURITY.md` §Phase 1 state. Highlights: no stack traces or credentials in responses (tested), log-injection-safe request ids (tested), mocks refused in production (tested), no DB access from workers (enforced), localhost-only binding, and a hygiene check against committing secrets or weights.

## 11. Documentation updated
README, CLAUDE.md, CHANGELOG, ARCHITECTURE (§9), API, DECISIONS (D-22…D-25), DEVELOPMENT_SETUP (rewritten), TESTING (rewritten), TROUBLESHOOTING/runbook (rewritten), SECURITY, AI_ENGINE_REGISTRY, GEOMETRY_PROCESSING, IMPLEMENTATION_PLAN, REQUIREMENT_TRACEABILITY.

## 12. Manual verification steps
1. `bash scripts/dev-setup.sh`, then `bash scripts/dev.sh deps`.
2. Start `api`, `inference`, `geometry` and `web` with `scripts/dev.sh` in four terminals.
3. Open http://127.0.0.1:3000. It shows "API 0.1.0: OK" and four components OK.
4. Stop the geometry worker. Within about 15 s, refreshing shows `worker:geometry: Degraded (no live heartbeat)`.
5. `docker compose -f infra/docker/compose.yaml stop postgres`. The page shows the API as Down, and `/api/v1/health/ready` returns 503.

## 13. Remaining limitations
- **CI has not run on GitHub**: the repo has no remote. The workflow calls the same `verify.sh` that passed locally, but runner behaviour (Docker, Node 22.19) is unverified.
- App services run natively, with no Dockerfiles for API or workers yet (NFR-09 Planned). The separate GPU worker image comes with Phase 5.
- No migrations or ORM yet (Phase 2). Readiness uses a direct psycopg connection per call.
- Web TS types are hand-written for the one health contract and guarded at runtime. Codegen from the JSON Schemas is planned for when the web app consumes more contracts.
- The queue library is not chosen (D-25).
- Two version pins are forced by the toolchain (D-24).

## 14. Final status: **PASS**
Supported by the clean-checkout `verify.sh` run in §8. Phase 2 (identity, workspaces, projects, tenant isolation) must not start until you approve.

### Open decisions, not blocking Phase 2
- Add Phase 4B, the mock end-to-end job slice (D-07)?
- Primary customer and object class (D-16)?
