# Database (planned — not implemented)

PostgreSQL is the source of truth (ADR-0004). Binaries live in object storage and never in DB large objects. Schema changes go through migrations only (tool chosen and verified in Phase 1; Alembic is the expected candidate for FastAPI and must be confirmed). Every migration needs a tested downgrade or a documented forward-only reason.

## Entities (PRD §9, extended by PB)
| Entity | Key fields | Phase |
|---|---|---|
| user | id, email (unique, normalized), password_hash, status, email_verified_at, created_at | 2 |
| session | id, user_id, created_at, expires_at, revoked_at, ip/ua (minimal) | 2 |
| workspace | id, owner_id, name, plan_id, limits, status | 2 |
| workspace_member | workspace_id, user_id, role ∈ {owner, admin, member}, invited_at | 2 |
| project | id, workspace_id, name, subject_type, status, created_at, archived_at, deleted_at | 2 |
| asset | id, workspace_id, project_id, type (source_image, normalized_image, raw_mesh, derived_mesh, preview, stl, manifest…), object_key, checksum, size, mime, parent_asset_id, retention_until | 3 |
| input_view | id, project_id, asset_id, view_role, sequence, qa_json | 3 |
| model_registry | id, model_id, version, adapter, capabilities_json, resource_profile, license_id, commercial_eligibility, capability_status, is_mock, enabled, health | 4 |
| generation_job | id, workspace_id, project_id, requested_by, status, idempotency_key, settings_json, route_plan_json, model_id, model_version, attempts, lease_owner, lease_expires_at, timestamps | 4B |
| job_stage | id, job_id, stage, attempt, status, started_at, finished_at, duration_ms, error_code, safe_message, diagnostics_ref | 4B |
| quality_report | id, job_id, mesh_asset_id, triangle_count, bounds_mm, watertight, manifold, components, warnings_json, score_version | 4B/7 |
| scene_revision | id, scene_id, revision, document_json (assembly contract), created_by, created_at | 8 |
| usage_ledger | id, workspace_id, job_id, metric, quantity, unit, event_time, idempotency key | 11 (basic in 4B) |
| audit_event | id, actor_id, workspace_id, action, target, metadata, created_at (append-only) | 2 |

## Integrity rules
- Every tenant-owned row carries `workspace_id`. Repositories require it as a parameter, which is tested in Phase 2.
- `UNIQUE(workspace_id, idempotency_key)` on generation_job.
- Job status transitions are validated in code **and** by a DB constraint or trigger on allowed transitions (decided in Phase 4B).
- `UNIQUE(project_id, view_role)` on active input views.
- Audit events are never updated or deleted by application roles.
