# Database (data model)

This is the playbook's DATA_MODEL document. PostgreSQL is the source of truth (ADR-0004). Binary data lives in object storage, never in database large objects. Schema changes are made only through Alembic migrations in `apps/api/migrations/` (D-33).

## Migrations
| Revision | Phase | Contents |
|---|---|---|
| `0001` | 2 | users, auth_sessions, email_tokens, workspaces, workspace_members, workspace_invitations, projects, audit_events, plus the audit append-only trigger |

Commands:
```bash
bash scripts/dev.sh migrate
```
For a downgrade in development only: `.venv/bin/alembic -c apps/api/alembic.ini downgrade -1`. Alembic reads `DATABASE_URL`; the URL is never stored in `alembic.ini`.

**Rollback strategy (D-33).** Every revision has a working downgrade, and CI proves it: `test_migrations_integration.py` migrates empty→head, checks for no drift between models and schema, downgrades to base (no tables or functions left) and upgrades again. In production, rollback means **forward-fix**: back up before each migration and ship a corrective revision. Downgrades in production are a last resort because they can drop data. The backup/restore drill is part of Phase 11.

## Implemented tables (Phase 2)
| Table | Key columns | Constraints and notes |
|---|---|---|
| `users` | id (uuid), email, password_hash (argon2id), status, email_verified_at | `email` unique and lowercase (CHECK). status ∈ active, disabled |
| `auth_sessions` | id, user_id, token_hash (sha256), expires_at, revoked_at, last_seen_at, user_agent | token_hash unique. No IP stored (D-27). Cascades with the user. |
| `email_tokens` | id, user_id, purpose, token_hash, expires_at, used_at | purpose ∈ verify_email, reset_password. Single-use; only the newest per purpose is valid. |
| `workspaces` | id, name, status, created_by | name not blank. status ∈ active |
| `workspace_members` | (workspace_id, user_id) PK, role | role ∈ owner, admin, member. **Partial unique index: one owner per workspace** |
| `workspace_invitations` | id, workspace_id, email, role, token_hash, expires_at, accepted_at, revoked_at | role ∈ admin, member. Email lowercase. Single-use, bound to the email |
| `projects` | id, workspace_id, name, status, created_by, archived_at, deleted_at | status ∈ active, archived, deleted. archived ⇒ archived_at set; deleted ⇒ deleted_at set. FK to workspace is RESTRICT. Partial listing index (workspace_id, created_at DESC, id DESC) excludes deleted rows. |
| `audit_events` | id, created_at, action, actor_user_id, workspace_id, target_type, target_id, request_id, details (jsonb) | **Append-only: a trigger rejects UPDATE and DELETE** (tested). No foreign keys, so records outlive what they mention. `details` holds ids and enum values only. |

All primary keys are random UUIDv4, so ids reveal nothing about other tenants' row counts or creation order. Constraint names follow a fixed naming convention (`apps/api/src/image2mesh_api/db.py`).

## Implemented tables (Phase 3, migration `0002`)
| Table | Purpose and key rules |
|---|---|
| uploads | One signed upload slot: declared type/size, quarantine key, status `pending → received → completed / rejected / expired`, SHA-256, expiry. |
| assets | One stored object each: kind (`original`, `normalized`, `thumbnail`), unique storage key, size, SHA-256, status `stored → purge_pending → purged` (row kept as a tombstone). |
| input_images | Accepted image: links to its upload and three assets, `view_role` (6 values), width/height, the sandbox `analysis` (JSONB, contract `ImageAnalysis`). Partial unique indexes: one active image per role, one active image per SHA-256, per project. |
| input_sets | One row per project: `draft`/`confirmed`, mode `single`/`multi`, acknowledged warning keys, revision, who/when confirmed. Reset to draft on every change. |

All four carry `workspace_id` and `project_id` (RESTRICT foreign keys), like every tenant table.

## Implemented tables (Phase 4, migration `0003`)
| Table | Purpose and key rules |
|---|---|
| engines | One row per reconstruction engine, keyed by `model_id`. **Code-owned** columns (version, adapter, implemented, is_mock, input_modes, max_views, accepted_view_roles, output_types, license_id, in_catalog) are copied from the shared catalogue by `python -m image2mesh_api.maintenance sync-engines`. **Admin-owned** columns (enabled, commercial_eligibility, capability_status, purposes, structures, categories, min_vram_gb, measured runtime, min input resolution, benchmark_version + scores, known_limitations) change only through the audited admin API. `revision` for optimistic locking. CHECK constraints: an enabled engine must be in the catalogue, implemented and verified, and a real engine must also be licence-approved with a recorded benchmark; `is_mock` ⇔ `mock-` id ⇔ `not_applicable` eligibility. Global, not tenant data. |
| users.is_platform_admin | New column (default false). Set only by `python -m image2mesh_api.admin_cli` (D-43). |

## Implemented tables (Phase 4B, migration `0004`)
| Table | Purpose and key rules |
|---|---|
| jobs | One generation job (PRD §9 `GenerationJob`, D-51). Tenant columns, `status` (PRD §11 states), current work `stage` (inference/geometry), purpose, structure, settings, the router decision (`route`), a snapshot of the confirmed inputs (normalized asset id, view role, SHA-256), `model_id` routed and `model_version` reported by the worker, `is_mock`, `idempotency_key` + `request_hash`, attempts per stage and in total, `retry_count`, lease (`lease_owner`, SHA-256 of the lease token, `lease_expires_at`, `stage_started_at`), `not_before` (backoff), `dispatched_at`, error code/message/retryable, `dead_lettered_at`, timestamps. CHECKs: valid status and stage; `finished_at` set exactly when terminal; lease columns all set or all null; no lease on a finished job; attempts within `max_attempts`; dead-lettered only when FAILED. `UNIQUE(requested_by, idempotency_key)`. Partial indexes for active jobs per workspace, live leases and the dead-letter queue. |
| job_events | Every status change and lease event: `seq` (unique per job), time, from/to status, stage, attempt, worker id, reason code, detail. **Append-only** (trigger, like `audit_events`). This is the PRD's stage history (`JobStage`): durations are the time between events. |
| quality_reports | One per job (`job_id` primary key): gate id, passed, and the contract `QualityReport` (checks, measurements, repairs, STL checksum and size, geometry version) verbatim. A later attempt replaces the earlier attempt's report. |
| assets (extended) | New kinds `raw_mesh` (OBJ, the unmodified model output), `print_stl`, `preview_glb`, and a nullable `job_id`. CHECK: an asset has a `job_id` exactly when it is a job output. Partial unique index: one stored asset per (job, kind); a retried stage's earlier output becomes `purge_pending`. Deleting a project marks job outputs for purging like every other asset. |

## Planned entities (PRD §9, extended by PB)
| Entity | Key fields | Phase |
|---|---|---|
| asset (extensions) | further kinds (derived_mesh, manifest…), parent_asset_id, retention_until | 7+ |
| scene_revision | id, scene_id, revision, document_json (assembly contract), created_by, created_at | 8 |
| usage_ledger | id, workspace_id, job_id, metric, quantity, unit, event_time, idempotency key | 11 (basic in 4B) |
| project.subject_type | allowed values depend on D-16 | after D-16 (D-32) |

## Integrity rules
- Every tenant-owned row carries `workspace_id`. Every service lookup is scoped through `workspaces.service.require()` (tested by the tenant isolation suite).
- `UNIQUE(requested_by, idempotency_key)` on jobs (4B). Keys are per user, so one user's key can never collide with, or reveal, another user's job.
- Job status transitions are validated in code against one table (`jobs/state.py`, every pair tested), always in a row locked with `SELECT … FOR UPDATE`, and every change appends a `job_events` row in the same transaction. The database enforces state *consistency* with CHECK constraints (see `jobs`) and keeps the history append-only. It does not hold a transition trigger: the allowed pairs live in one place, in code.
- `UNIQUE(project_id, view_role)` on active input views (3).
- Audit events cannot be updated or deleted (trigger, Phase 2). In production the application role will also get INSERT/SELECT only on this table (Phase 11). Tests truncate it between cases, which the trigger allows because TRUNCATE is not a row operation.

## Local databases
| Database | Used by |
|---|---|
| `image2mesh` | development (`scripts/dev.sh`) |
| `image2mesh_test` | integration tests (recreated each run) |
| `image2mesh_migration_test` | migration round-trip test |
| `image2mesh_smoke` | `verify.sh` smoke step |
