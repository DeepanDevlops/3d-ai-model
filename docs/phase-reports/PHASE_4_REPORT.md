# Phase 4 Report — Purpose profiles, engine registry and router

Date: 2026-12-11. Scope: PB Phase 4 ("model selection becomes data-driven and replaceable"). No heavy model was integrated, no weights were downloaded, and no new dependencies, paid services or licence-relevant changes were added.

## Plan (as executed)
1. Baseline: `bash scripts/verify.sh` → **PASS** before any change (130 unit, 135 integration, 19 web tests, smoke).
2. Contracts: purpose/structure enums, engine catalogue as the single source of code-owned engine facts, GPU memory in heartbeats.
3. `engine_registry` module: table + DB guards, catalogue sync, platform-admin API with audit.
4. Platform admin flag and CLI.
5. `routing` module: profiles, pure router, profiles and preview endpoints.
6. Web: purpose/structure selector with route explanation.
7. Tests, docs, traceability, changelog, this report.

## Files
| Area | Files |
|---|---|
| Contracts (0.3.0) | `packages/contracts/src/image2mesh_contracts/profiles.py` (new), `engines.py` (new), `worker.py` (`gpu_vram_gb`), `__init__.py`; schemas `engine_spec` (new), `worker_heartbeat`; OpenAPI regenerated (33 paths, was 29) |
| Engine registry | `apps/api/src/image2mesh_api/modules/engine_registry/{models,schemas,service,router}.py` (new); migration `0003_engine_registry_and_platform_admin.py` (new) |
| Routing | `apps/api/src/image2mesh_api/modules/routing/{profiles,policy,schemas,service,router}.py` (new) |
| Identity / admin | `identity/models.py` (`is_platform_admin`), `identity/service.py` (grant/revoke/list), `identity/deps.py` (`PlatformAdmin`), `admin_cli.py` (new) |
| API wiring | `main.py`, `health.py` (`inference_workers()` probe), `maintenance.py` (`sync-engines`), `models_registry.py` |
| Workers | `workers/inference/.../adapters/mock_cube.py` (metadata from catalogue), `registry.py` (`check_vram`), `main.py` (`WORKER_GPU_VRAM_GB`); `packages/common/.../worker_runtime.py` |
| Web | `apps/web/src/lib/routing.ts` + test (new), `components/RoutePreview.tsx` (new), `app/projects/[id]/page.tsx` |
| Tests | `apps/api/tests/test_routing_policy.py` (new), `test_engine_registry_integration.py` (new), `test_tenant_isolation_integration.py`, `test_migrations_integration.py`, `conftest.py`, `apiclient.py`; `workers/inference/tests/test_mock_adapter.py` |
| Scripts | `scripts/dev.sh` (`migrate` also syncs engines), `scripts/verify.sh` (smoke syncs engines), `scripts/export_schemas.py` |
| Docs | `AI_ENGINE_REGISTRY.md` (registry, routing rules, onboarding checklist), `API.md`, `DATABASE.md`, `SECURITY.md`, `DECISIONS.md` (D-43–D-48), `DEVELOPMENT_SETUP.md`, `IMPLEMENTATION_PLAN.md`, `REQUIREMENT_TRACEABILITY.md`, `CHANGELOG.md`, `CLAUDE.md`, `.env.example` |

## What was built against the PB Phase 4 prompt
| PB requirement | Result |
|---|---|
| Purpose profiles 3D_PRINT, GAMING_REALTIME, WEBSITE_GLTF, ANIMATION_RIGGING, AR_VR, GENERAL_EDITABLE | `Purpose` enum + profiles. 3D_PRINT is `experimental`; the rest are `planned` and answer UNSUPPORTED (D-44). Nothing claims `verified`. |
| Structure profiles SINGLE_MESH, SEPARATE_PARTS, HYBRID_ASSEMBLY, ARTICULATED_ASSEMBLY | `Structure` enum + profiles, with allowed structures per purpose. Only SINGLE_MESH is `experimental`. |
| Registry fields: model_id, version, adapter, input modes, max views, categories, purposes, min VRAM, output types, runtime estimate, licence reference, commercial approval, enabled, benchmark score version | All present in `engines`, plus structures, accepted view roles, implemented, in_catalog, min input resolution, per-purpose benchmark scores, known limitations, revision. Runtime is stored only when measured (null now). |
| Router: user purpose/structure first | Profile checks run before anything else. |
| Filters by real capabilities and commercial licence approval | Code-owned capabilities come from the catalogue that the worker's adapters also use (tested); licence must be `approved`. |
| Considers image quality, view count, subject category, GPU capacity, queue age, measured benchmark | Blocking findings and unconfirmed inputs → NEED_MORE_INPUT; per-engine minimum resolution; acknowledged advisories reported; view count and roles; category (only `UNKNOWN` exists, D-38); declared VRAM from live heartbeats; queue age (always unknown until 4B, D-47); measured benchmark per purpose. |
| Explains selected route and fallback | Reasons, warnings, ranked list, every exclusion with all failed rules. |
| Never claims single-view is multi-view | `SINGLE_VIEW_ONLY` exclusion; `MULTI_VIEW_NOT_AVAILABLE` instead of a silent downgrade; input modes not admin-editable (D-45). |
| NEED_MORE_INPUT or UNSUPPORTED | Both, plus `UNAVAILABLE` for "suitable engine but no capacity / worker status unknown" (D-46). |
| Admin-only enable/disable and capability editing with audit | `/api/v1/admin/engines` for platform admins (CLI-granted, D-43); optimistic lock; audit with actor and old/new values; enable rules enforced in the service **and** by DB CHECK constraints. |

## Commands executed (key)
```
bash scripts/verify.sh                                  # baseline: VERIFY: PASS
.venv/bin/alembic -c apps/api/alembic.ini revision --autogenerate --rev-id 0003 -m "engine registry and platform admin"
.venv/bin/alembic -c apps/api/alembic.ini check         # No new upgrade operations detected.
.venv/bin/python -m image2mesh_api.maintenance sync-engines   # engines_registered=2 engines_changed=0 engines_retired=0
.venv/bin/python -m image2mesh_api.maintenance sync-engines   # engines_registered=0 engines_changed=0 engines_retired=0
.venv/bin/python scripts/export_schemas.py && .venv/bin/python scripts/export_openapi.py
bash scripts/verify.sh                                  # final run below
```
The migration was reviewed by hand: autogenerate wrote `LIKE 'mock-%%'` in a CHECK constraint; it was replaced by `left(model_id, 5) = 'mock-'` in model and migration, and type hints/docstring were tidied. The schema-drift test confirms model and migration agree.

## Final regression run — `bash scripts/verify.sh`
```
PASS  Phase 0 documentation gate
PASS  Python format (ruff)
PASS  Python lint (ruff)
PASS  Python types (mypy --strict)
PASS  Contracts and OpenAPI drift
PASS  Python unit tests          203 passed (was 130)
PASS  Web lint (eslint)
PASS  Web types (tsc)
PASS  Web unit tests (vitest)    23 passed (was 19)
PASS  Repository hygiene
PASS  Start PostgreSQL + Redis (compose)
PASS  Python integration tests   177 passed (was 135)
PASS  Web production build
PASS  Smoke: API + workers + web start independently
       engine catalogue synced: engines_registered=2 engines_changed=0 engines_retired=0
       production correctly refuses mock adapter
VERIFY: PASS
```
The first full run after implementation failed on two items, both fixed before the run above: mypy rejected a mixed-type list in one test, and the migration test's expected table set did not yet include `engines`. Separately, running `sync-engines` by hand first failed because the standalone command did not load the `users` table model that `engines.updated_by` references (the tests had it loaded). Both CLI entry points now load every model; the smoke test now runs the command.

## Routing verification (PB Phase 4 checklist)
| Check | Evidence |
|---|---|
| Table-driven tests across all purposes | `test_every_purpose_and_structure`: 6 × 4 = 24 combinations; only (3D_PRINT, SINGLE_MESH) routes today. |
| View counts | Single on single-view; multi on multi-view; single on multi-view-only (`NEEDS_MORE_VIEWS`); multi on single-view-only (`MULTI_VIEW_NOT_AVAILABLE`); too many views; unaccepted roles. |
| Poor quality | Blocking finding → `INPUT_BLOCKING`; below engine resolution floor → `INPUT_RESOLUTION_TOO_LOW`; acknowledged advisories carried into warnings. |
| Unknown category | Restricted engine excluded (`CATEGORY_UNKNOWN`); open engine routed with a warning. |
| No GPU | No worker, 12 GB worker for a 16 GB engine → `UNAVAILABLE`; 24 GB worker → routed (unit and integration, including the real `trellis-image-large` row). Redis unreadable → `WORKER_STATUS_UNAVAILABLE`. |
| Licence-blocked models | `pending_legal` and `blocked` excluded with `LICENSE_NOT_APPROVED`. |
| Never chooses disabled/unapproved | Randomised sweep of 3,000 registry states (seeded): primary and fallback always enabled, implemented, in catalogue, verified, approved (or mock outside production), never a mock in production, input mode and view count supported, enough VRAM. The test also asserts that more than 50 of the 3,000 states produced a real route, so the sweep is not only refusals. |
| Mutation checks | Ignoring the `enabled` flag → **5 failures**. Letting single-view engines take multi-view input → **2 failures** (the max-views rule still excluded them, a second line of defence). File restored; 71/71 pass. |

## Security / tenant isolation — PASS
- Tenant suite: routing preview added → **23 request types × 3 project states = 69 cases, all 404 and indistinguishable from random ids**; victim data unchanged and no audit event by the attacker.
- Route coverage now has an `ADMIN_ONLY` class. Every admin route: anonymous 401; signed-in non-admin 403 `ADMIN_REQUIRED`, identical (apart from the request id) for real and made-up engine ids; nothing changed.
- Platform admin can only be granted by CLI (tested end to end with audit); revocation takes effect on the next request (tested).
- DB refuses unsafe engine states even for raw SQL (4 cases tested). Admin API refuses code-owned edits (input modes, max views, mock flag) and invalid eligibility/benchmark/category values (10 cases); stale revisions refused.
- Production: catalogue sync retires mocks, enabling a mock is refused (`MOCK_IN_PRODUCTION`), router excludes mocks.
- Preview writes nothing (audit count unchanged, tested) and hides operator-only exclusions from non-admins.

## Decisions taken (D-43 to D-48, in DECISIONS.md)
D-43 platform admins (CLI-only grant); D-44 honest profile availability; D-45 code-owned vs admin-owned engine facts and catalogue sync; D-46 router outcomes and rules (incl. `UNAVAILABLE`); D-47 preview only, nothing persisted, queue age unknown until 4B; D-48 declared worker VRAM in heartbeats.

## Risks and limits
- **No real engine and no benchmark:** every real-world ranking input (benchmark scores, measured runtime, queue age) is empty, so today the router can only pick the development mock. That is intended: PB §9 warns against building a multi-engine router before one real model is measured.
- **TRELLIS row facts are vendor claims** (16 GB, single image, MIT) recorded from AI_ENGINE_REGISTRY.md; version is `unpinned`. It cannot be enabled until Phase 5 implements, verifies, legally approves and benchmarks it.
- **Declared VRAM is trusted** operator configuration, not measured free memory.
- **Admin UI is API-only** (interactive docs). D-12 web admin route can come with Phase 10/11.
- **Category routing is mostly theoretical** until a classifier is approved (D-16, D-38).
- Platform-admin grant depends on shell access to a host with the database URL; that host is the trust boundary.
- Still open from before: D-07 (Phase 4B insertion), D-16, D-19, D-30, D-35 storage provider.

## Final status: **PASS**
All Phase 4 verification items pass, the full regression suite passes, and tenant isolation holds for every new route. **The next phase (4B, job orchestration and mock vertical slice, if D-07 is approved; otherwise Phase 5) will not start until you approve it.**
