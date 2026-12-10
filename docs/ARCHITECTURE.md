# System Architecture

Status: backend (ADR-0002) and primary model (ADR-0011) accepted. Phase 1 skeleton implemented (§9). Built on PRD §6, PB §2 and ADRs 0001–0011.

## 1. Shape of the system
A **modular-monolith control plane** plus **independently deployable workers** (ADR-0003). There is no microservice estate. The worker boundary exists because GPU inference and mesh processing have different hardware, scaling, security and failure profiles from the API.

```
Browser (Next.js, R3F viewer)
   │ HTTPS, JSON, cursor pagination, stable error codes
   ▼
Control plane (FastAPI modular monolith) ────────► PostgreSQL (source of truth)
   │ identity · workspaces · projects · assets · input_qa
   │ engine_registry · routing · jobs · scenes · exports
   │ usage · admin · audit
   │           │ enqueue job-stage message (id only)
   │           ▼
   │        Redis (dispatch + cache, NOT state)
   │           │                     │
   │           ▼                     ▼
   │   Inference worker        Geometry worker
   │   (Python, GPU, remote)   (Python, CPU, local OK)
   │   adapters: mock-*, real  trimesh-based pipeline
   │           │                     │
   ▼           ▼                     ▼
Object storage (local FS in dev → S3-compatible) — private, signed URLs
```

## 2. Control-plane modules
| Module | Owns | Key rules |
|---|---|---|
| identity | users, credentials, sessions, email verification, password reset | Secure password hashing (algorithm chosen and verified in Phase 2) |
| workspaces | workspace, membership, roles (owner/admin/member) | Every resource query is scoped by workspace id from the session, never from client input |
| projects | project lifecycle (create/rename/archive/delete) | Soft delete then scheduled artifact deletion, audited |
| assets | asset metadata, upload authorization, signed download URLs | Server generates object keys. Client keys are never trusted. |
| input_qa | intake validation, QA metrics, view bundle validation | Calls lightweight CPU checks. Heavy models go through workers. |
| engine_registry | model registry, capability declarations, licence status | Disabled or unapproved models are never routable |
| routing | purpose/structure + input → route plan | Pure, deterministic and table-tested (PB Ph4) |
| jobs | job state machine, stages, leases, retries, DLQ, idempotency | All transitions persisted. Workers report through internal endpoints. |
| scenes | assembly/scene revisions, part tree | Non-destructive revisions (SCENE_AND_ASSEMBLY.md) |
| exports | purpose validation and export artifacts | Reopen and validate before offering |
| usage | usage ledger, quotas, plan limits | Ledger entries are idempotent per job |
| admin | admin endpoints | Role-checked and audited |
| audit | append-only audit events | No secrets or image content in audit metadata |

Dependency direction: `api routers → module services → repositories`. Cross-module calls go through service interfaces only. `audit` and `usage` are leaf modules. An import-linter style check is planned for Phase 1 CI.

## 3. Workers
- **Inference worker**: pulls a job id, loads inputs from object storage through scoped credentials, runs the selected adapter, writes the **raw** artifact plus metadata (checkpoint hash, revision, VRAM peak, runtime) and reports back. Neither worker has DB credentials (SEC-04, D-22). It reports status to the control plane over an authenticated internal API.
- **Geometry worker**: reads the raw mesh and produces versioned derived meshes, a quality report, preview GLB and exports. It is CPU only and runs locally on the Mac.
- Both are idempotent (JOB-02). They heartbeat a lease and stop at safe checkpoints on cancellation.

## 4. Contracts (`packages/contracts`)
- OpenAPI for the public API (generated from FastAPI and checked in CI).
- JSON Schemas for: job messages, worker status reports, adapter metadata, quality report, assembly/scene document, export manifest. TypeScript and Python types are generated from them so web and workers cannot drift.

## 5. Data flow for one job
1. Client creates a project, requests upload authorization, uploads, and registers views with roles.
2. Preflight runs `input_qa` and stores warnings. Blocking errors stop the flow.
3. Client submits a job with an idempotency key, purpose, structure, preset and dimensions. `routing` produces a route plan (or NEED_MORE_INPUT / UNSUPPORTED).
4. `jobs` persists CREATED → INPUT_VALIDATION → QUEUED and enqueues an inference message.
5. Inference worker: INFERENCE_RUNNING → raw artifact.
6. Geometry worker: GEOMETRY_PROCESSING → QUALITY_CHECK → EXPORTING → SUCCEEDED (or FAILED with safe code).
7. Client polls `GET /jobs/{id}` (SSE optional later), views the preview, and requests a signed download URL.

## 6. Deployment shapes
- **Local dev (Mac M1, 8 GB)**: Docker Compose for Postgres and Redis. API, web and geometry worker run natively or in containers. The inference worker runs **mock adapters only**.
- **Remote GPU experiment**: an inference worker container or notebook on a free GPU, connected only for benchmark runs and never needed for tests (DEPLOYMENT.md).
- **Future AWS**: documented in DEPLOYMENT.md and not deployed.

## 7. Cross-cutting
- Observability: structured JSON logs with request_id, job_id and workspace_id (no PII and no image content), metrics per stage, and traces in Phase 11.
- Configuration: environment variables validated at startup. Secrets come only from env or a secret manager. `.env.example` arrives in Phase 1.
- Errors: stable error codes. User-safe messages are kept separate from internal diagnostics (SEC-10).

## 8. Risks tied to architecture
See `phase-reports/PHASE_0_REPORT.md` §Risks.

## 9. What exists after Phase 1
| Piece | Implemented | Not yet |
|---|---|---|
| `apps/api` | App factory, settings from env, request-id middleware, JSON access log, uniform error envelope, `/api/v1/health/live` and `/ready` (PostgreSQL, Redis, worker heartbeats) | Feature modules (Phase 2+), DB migrations (Phase 2) |
| `workers/inference` | Adapter contract (`validate_capabilities`, `estimate_resources`, `generate`, `normalize_output`, `metadata`), `mock-cube` dev adapter, registry that refuses mocks in production, heartbeat loop, `--check` | Job consumption (4B), real models (5) |
| `workers/geometry` | Read-only mesh inspection (triangles, components, watertight, winding, degenerate faces, bounds), toolchain self-test, heartbeat loop, `--check` | Repair, export, quality gate (4B/7) |
| `packages/contracts` | Pydantic models: AdapterMetadata (enforces mock rules and single-view `max_views=1`), ErrorEnvelope, HealthReport, WorkerHeartbeat. Generated JSON Schemas plus OpenAPI with drift check. | Job messages, quality report, assembly schema (4B/8). TS type generation (when web consumes them). |
| `packages/common` | JSON logging, heartbeat publish/read, worker run loop with signal handling | — |
| `apps/web` | Next.js app with a server-rendered status page reading live readiness. Strict TS. Lint and tests. | Any product UI (Phase 2+) |
| Boundaries | `tests/architecture/test_boundaries.py` enforces §2 rules and "no DB driver in workers" | — |

Worker liveness is a Redis key per worker with a TTL (`image2mesh:worker:<kind>:<id>`). A stopped worker disappears within the TTL. Job leases will live in PostgreSQL (ADR-0004), not in these keys.

## 10. What Phase 2 added
| Module (`apps/api/src/image2mesh_api/modules/`) | Owns | Public surface used by others |
|---|---|---|
| `identity` | users, sessions, email tokens; register/verify/login/reset | `service.Authenticated`, `deps.CurrentUser`, `schemas.normalize_email` |
| `workspaces` | workspaces, members, invitations; **the authorization gate** `require()` and the permission table | `service.require/create_workspace`, `roles.Action/Role` |
| `projects` | projects | — |
| `audit` | append-only audit events | `service.record()` |

Shared infrastructure outside the modules: `db.py` (engine and a per-request `UnitOfWork` that commits explicitly and sends mail only after commit), `tokens.py`, `ratelimit.py`, `csrf.py`, `mail.py`, `pagination.py`. The architecture test enforces that modules use one another only through `service`, `deps`, `roles` and `schemas`, and never import the app.

Request path for a project read: cookie → `deps.current_user` (session lookup by token hash) → `projects.service.get` → load project (not deleted) → `workspaces.service.require(project.workspace_id, user, VIEW)` → 404 if not a member. Every write appends an audit event in the same transaction.
