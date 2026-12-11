# API

Status: Phase 2 implements authentication, workspaces, membership, invitations and projects, on top of the Phase 1 health endpoints and error format. The authoritative contract is the generated **`packages/contracts/openapi/api-v1.json`**, regenerated with `python scripts/export_openapi.py` and drift-checked by `scripts/verify.sh`. The rest of this file is the planned design from PRD §10.

## Conventions
- All public endpoints use the `/api/v1` prefix.
- Auth (**implemented**, D-27): `POST /auth/login` sets the `i2m_session` cookie (HttpOnly, SameSite=Lax, Secure in production, 7-day absolute expiry). Unsafe methods with a foreign `Origin` or `Sec-Fetch-Site: cross-site` get 403 `CSRF_ORIGIN_REJECTED`. Every endpoint except health and the public auth endpoints returns 401 `UNAUTHENTICATED` without a valid session (tested over all routes).
- Ownership is checked on every request (**implemented**). A resource in another workspace returns **404**, byte-identical to a never-existing id, so its existence cannot be inferred (PB Ph2). A member who lacks a permission gets 403 `FORBIDDEN`, because they already know the workspace exists.
- Errors (**implemented**): `{ "error": { "code": "STABLE_CODE", "message": "user-safe text", "request_id": "..." } }`. No stack traces. Codes so far: NOT_FOUND, METHOD_NOT_ALLOWED, VALIDATION_ERROR, INTERNAL_ERROR and the other HTTP-status codes in `apps/api/src/image2mesh_api/errors.py`.
- Every response carries `X-Request-ID`. A caller-supplied id is kept only if it matches `[A-Za-z0-9._-]{8,64}`, otherwise a new one is generated.
- Interactive docs at `/api/docs` and the schema at `/api/openapi.json` are disabled when `APP_ENV=production`.
- Pagination (**implemented**): `?limit=` (1–100, default 20) and an opaque `cursor`, returning `next_cursor` (null on the last page). Newest first.
- Job creation needs the `Idempotency-Key` header.
- Rate limits (**implemented for auth**): 429 `RATE_LIMITED` with `Retry-After`. Login 5 per 15 min per email and 20 per IP; register 10 per hour per IP; emails 3 per hour per address and 10 per IP; token use 20 per 15 min per IP. If Redis is down, auth answers 503 (fail closed). Upload and job creation limits come in Phases 3 and 4B.
- Client-supplied object keys are never accepted.

## Endpoints (from PRD §10, with phase)
| Method | Path | Purpose | Phase |
|---|---|---|---|
| GET | /api/v1/health/live | Liveness, no dependency checks (**implemented**) | 1 |
| GET | /api/v1/health/ready | PostgreSQL + Redis required (503 if down). Worker heartbeats reported as ok/degraded. (**implemented**) | 1 |
| POST | /api/v1/auth/register | Create an unverified account and a "Personal" workspace. Always 202 with the same body (D-28). (**implemented**) | 2 |
| POST | /api/v1/auth/verify-email, /verify-email/resend | Use or re-send the email link (resend always 202) (**implemented**) | 2 |
| POST | /api/v1/auth/login, /logout | Sign in (needs a verified email) and sign out (**implemented**) | 2 |
| GET | /api/v1/auth/me | Current user (**implemented**) | 2 |
| GET / DELETE | /api/v1/auth/sessions, /sessions/{id} | List or revoke your own sessions; another user's id is 404 (**implemented**) | 2 |
| POST | /api/v1/auth/password-reset/request, /confirm | Reset by email link. Request is always 202; confirm revokes every session (**implemented**) | 2 |
| POST | /api/v1/auth/password/change | Change password; revokes your other sessions (**implemented**) | 2 |
| GET / POST | /api/v1/workspaces | Your workspaces with your role; create one (you become owner) (**implemented**) | 2 |
| GET / PATCH | /api/v1/workspaces/{id} | Read; rename (owner/admin) (**implemented**) | 2 |
| GET | /api/v1/workspaces/{id}/members | Members with role and email (any member) (**implemented**) | 2 |
| PATCH / DELETE | /api/v1/workspaces/{id}/members/{user_id} | Change role (owner only); remove (owner, or admin for members) or leave (**implemented**) | 2 |
| GET / POST / DELETE | /api/v1/workspaces/{id}/invitations[/{invitation_id}] | List, create and revoke invitations (owner/admin) (**implemented**) | 2 |
| POST | /api/v1/invitations/accept | Accept with the emailed token; must be signed in as the invited address (**implemented**) | 2 |
| POST | /api/v1/projects | Create a project in a workspace you belong to (**implemented**) | 2 |
| GET | /api/v1/projects?workspace_id= | List, paginated; `include_archived=true` adds archived projects (**implemented**) | 2 |
| GET / PATCH | /api/v1/projects/{id} | Read; rename and/or archive/restore (`status`) (**implemented**) | 2 |
| DELETE | /api/v1/projects/{id} | 202 `deletion_scheduled` (owner/admin). Hidden immediately and audited; stored files purged right after (D-31, D-41) (**implemented**) | 2, 3 |
| POST | /api/v1/projects/{id}/uploads | `{content_type, size_bytes, filename?}` → signed single-use PUT URL (10 min), `upload_id`, `max_bytes`. Edit permission; project must be active (**implemented**) | 3 |
| PUT | /api/v1/uploads/{upload_id}?expires=&signature= | Raw file bytes. **The signature is the credential** (no cookie). Size must equal the declared size; second use is 409 (**implemented**) | 3 |
| POST | /api/v1/projects/{id}/uploads/{upload_id}/complete | `{view_role?, filename?}` → runs sandboxed preflight; 201 with the image, or 422 with a rejection code (**implemented**) | 3 |
| GET | /api/v1/projects/{id}/inputs | Images (signed 5-min links to thumbnail/normalized/original), metrics, findings with keys, mode, status, `can_confirm` (**implemented**) | 3 |
| PATCH / DELETE | /api/v1/projects/{id}/inputs/{image_id} | Set/clear `view_role`; remove (files purged after commit) (**implemented**) | 3 |
| POST | /api/v1/projects/{id}/inputs/confirm | `{mode: single|multi, acknowledged_warnings: [keys]}` → 204, or 409/422 (**implemented**) | 3 |
| GET | /api/v1/assets/{asset_id}/content?expires=&signature= | Signed download of a stored file; `nosniff`, `CSP: sandbox`, originals as attachment (**implemented**) | 3 |
| GET | /api/v1/routing/profiles | Purpose and structure profiles with honest availability (`experimental` / `planned`) and allowed structures per purpose (**implemented**) | 4 |
| POST | /api/v1/projects/{id}/routing/preview | `{purpose, structure, preferred_model_id?}` → outcome `ROUTED` / `NEED_MORE_INPUT` / `UNSUPPORTED` / `UNAVAILABLE`, primary + fallback, reasons, warnings, ranked engines, exclusions with every reason. Any member (view permission). A preview: nothing is stored or queued. Operator-only exclusions (disabled, unapproved...) are counted in `hidden_exclusions` for non-admins (**implemented**) | 4 |
| POST | /api/v1/projects/{id}/jobs | `{purpose, structure, preferred_model_id?, settings: {longest_dimension_mm}}` with a required `Idempotency-Key` header (8–100 chars). Re-runs the router, snapshots the confirmed inputs and stores the decision; 201 `QUEUED`. The same key with the same body returns the same job (200); with a different body 409. Edit permission (**implemented**) | 4B |
| GET | /api/v1/projects/{id}/jobs | The project's latest 50 jobs (**implemented**) | 4B |
| GET | /api/v1/jobs/{id} | Status, work stage, engine and the version the worker reported, `is_mock`, route warnings, attempts, next retry time, error, `can_cancel` / `can_retry`, and the persisted event history (**implemented**) | 4B |
| POST | /api/v1/jobs/{id}/cancel | Cancel an active job. A worker still holding it loses its lease and drops the work (**implemented**) | 4B |
| POST | /api/v1/jobs/{id}/retry | Retry a FAILED job from the stage that failed, unless retrying cannot change the result (e.g. `PRINT_GATE_FAILED`) (**implemented**) | 4B |
| GET | /api/v1/jobs/{id}/result | Quality report (checks, measurements, repairs), notes (STL is geometry only, mock notice), and once SUCCEEDED signed 5-min links to the preview GLB and the binary STL. This replaces the planned `POST /assets/{id}/download-url`: links come only with an authorized result read (**implemented**) | 4B |
| GET/PATCH | /api/v1/scenes/{id} | Assembly read/revise | 8 |
| GET | /api/v1/admin/engines, /api/v1/admin/engines/{model_id} | Engine registry rows. **Platform admins only** (D-43): signed-in non-admins get 403 before any lookup (**implemented**) | 4 |
| PATCH | /api/v1/admin/engines/{model_id} | Edit admin-owned fields with `revision` (optimistic lock): enabled, commercial eligibility, capability status, purposes, structures, categories, VRAM, measured runtime, minimum input resolution, benchmark version + scores, limitations. Code-owned facts (input modes, max views, outputs, licence id) are refused. Enabling checks the onboarding rules. Audited with old and new values (**implemented**) | 4 |
| GET | /api/v1/admin/jobs/dead-letter | Dead-lettered jobs, newest first. Platform admins only (**implemented**) | 4B |
| POST | /api/v1/admin/jobs/{id}/retry | Retry a dead-lettered job; audited with `via=admin` (**implemented**) | 4B |

## Internal worker API (Phase 4B, D-49)
Not for browsers. `Authorization: Bearer <worker-kind token>`; a session cookie gets 401 `WORKER_AUTH_REQUIRED`. Bodies are the contracts in `packages/contracts/src/image2mesh_contracts/jobs.py` (JSON Schemas in `packages/contracts/schemas/job_*.schema.json`).

| Method | Path | Body → answer |
|---|---|---|
| POST | /internal/v1/jobs/{id}/claim | `ClaimRequest {stage, worker_id, adapters}` → `Claim {attempt, lease_token, lease_seconds, model_id, settings, inputs[signed links + sha256] or raw_mesh_url}` |
| POST | /internal/v1/jobs/{id}/heartbeat | `{lease_token}` → `{lease_seconds}` (renews the lease) |
| POST | /internal/v1/jobs/{id}/progress | `{lease_token, status: QUALITY_CHECK|EXPORTING}` → 204 (geometry only; repeated reports are idempotent) |
| PUT | /internal/v1/jobs/{id}/artifacts/{raw_mesh|print_stl|preview_glb} | raw bytes, header `X-Lease-Token` → 204. Inference may upload `raw_mesh` (OBJ), geometry `print_stl` and `preview_glb`. Header/size sanity checks only; no mesh parsing in the API |
| POST | /internal/v1/jobs/{id}/complete | `{lease_token, provenance}` (inference) or `{lease_token, report}` (geometry) → 204 |
| POST | /internal/v1/jobs/{id}/fail | `{lease_token, code, message, retryable}` → 204 |

Workers must drop their work on `LEASE_LOST`, `JOB_NOT_ACTIVE`, `JOB_ALREADY_CLAIMED`, `WRONG_STAGE`, `JOB_NOT_DUE` or `ADAPTER_NOT_SERVED` (409).

## Error codes (Phases 2–4B)
| Code | HTTP | Meaning |
|---|---|---|
| UNAUTHENTICATED | 401 | No valid session |
| INVALID_CREDENTIALS | 401 | Login failed (any reason: unknown email, wrong password, disabled account) |
| EMAIL_NOT_VERIFIED | 403 | Correct password but email not yet verified |
| INVALID_TOKEN | 400 | Email or invitation link invalid, used, expired, or meant for another address |
| INVALID_CURRENT_PASSWORD | 400 | Password change with a wrong current password |
| FORBIDDEN | 403 | Member of the workspace, but the role does not allow this action |
| NOT_FOUND | 404 | Does not exist **or** belongs to a workspace you are not in |
| ALREADY_MEMBER | 409 | Invitation for someone already in the workspace |
| OWNER_ROLE_IMMUTABLE / OWNER_CANNOT_LEAVE | 409 | Ownership cannot change in this release (D-26) |
| CSRF_ORIGIN_REJECTED | 403 | Unsafe request from a foreign origin |
| RATE_LIMITED | 429 | Too many attempts; see `Retry-After` |
| INVALID_CURSOR | 422 | Pagination cursor could not be decoded |
| VALIDATION_ERROR | 422 | Body or query failed validation (names the fields) |
| SIGNED_URL_INVALID / SIGNED_URL_EXPIRED | 403 | Signed link tampered with, for another resource/purpose, or expired. Checked before any lookup, so it says nothing about whether the resource exists |
| FILE_TOO_LARGE | 413 | Declared or streamed size over `UPLOAD_MAX_BYTES` |
| UPLOAD_SIZE_MISMATCH / EMPTY_UPLOAD | 400 | Bytes received differ from the declared size / no bytes |
| UPLOAD_ALREADY_RECEIVED / UPLOAD_NOT_RECEIVED / UPLOAD_ALREADY_PROCESSED | 409 | Single-use upload link already used / complete before PUT / complete twice or after expiry |
| TOO_MANY_PENDING_UPLOADS / INPUT_LIMIT_REACHED | 409 | More than 8 open uploads / more than 4 images |
| DUPLICATE_IMAGE / VIEW_ROLE_TAKEN | 409 | Same file already in the project / label already used |
| PROJECT_ARCHIVED | 409 | Inputs of an archived project cannot change |
| UNSUPPORTED_FORMAT, CORRUPT_IMAGE, IMAGE_TOO_MANY_PIXELS, IMAGE_TOO_SMALL, ANIMATED_IMAGE_UNSUPPORTED, IMAGE_PROCESSING_FAILED | 422 | File rejected by preflight (see `INPUT_GUIDE.md`) |
| IMAGING_BUSY | 503 | All sandbox slots busy for longer than the timeout |
| INPUTS_BLOCKED / WARNINGS_NOT_ACKNOWLEDGED | 409 | Confirmation refused: blocking findings remain / advisory findings not acknowledged |
| BLOCKING_ISSUE_NOT_OVERRIDABLE / UNKNOWN_ACKNOWLEDGEMENT | 422 | Tried to acknowledge a blocking finding / a key that no longer applies |
| ADMIN_REQUIRED | 403 | Platform admin route; the caller is signed in but not a platform admin |
| ENGINE_REVISION_CONFLICT | 409 | Engine changed since it was read; reload and re-apply |
| ENGINE_NOT_ENABLEABLE | 409 | Enabling (or keeping enabled) an engine that fails the onboarding rules; the message lists them (`NOT_IN_CATALOG`, `NOT_IMPLEMENTED`, `CAPABILITY_NOT_VERIFIED`, `LICENSE_NOT_APPROVED`, `BENCHMARK_MISSING`, `MOCK_IN_PRODUCTION`) |
| ELIGIBILITY_INVALID | 422 | Mocks are always `not_applicable`; real engines never are |
| BENCHMARK_VERSION_REQUIRED | 422 | Benchmark scores sent without a benchmark version |

| IDEMPOTENCY_KEY_REUSED | 409 | The `Idempotency-Key` was already used by you for a different job request |
| ROUTE_NOT_AVAILABLE | 409 | No engine can take the job now; the message carries the router outcome and reason codes |
| INPUTS_NOT_CONFIRMED | 409 | Confirm the input images first |
| TOO_MANY_ACTIVE_JOBS | 409 | The workspace already has the maximum number of active jobs (3) |
| JOB_FINISHED | 409 | Cancel on a finished job |
| JOB_NOT_RETRYABLE | 409 | Retry on a job that is not FAILED, or whose failure a retry cannot change |
| JOB_NOT_DEAD_LETTERED | 409 | Admin retry on a job that is not in the dead-letter queue |
| RESULT_UNAVAILABLE | 409 | The job succeeded but its files were deleted (project deletion) |
| WORKER_AUTH_REQUIRED | 401 | Internal API without a valid worker token |
| LEASE_LOST, JOB_NOT_ACTIVE, JOB_ALREADY_CLAIMED, WRONG_STAGE, JOB_NOT_DUE, ADAPTER_NOT_SERVED | 409 | Internal API: the work is not (or no longer) this worker's |
| ARTIFACT_NOT_ALLOWED / ARTIFACT_INVALID / ARTIFACT_TOO_LARGE | 409 / 422 / 413 | Internal API: wrong output for the stage / not the declared file type / over `JOB_ARTIFACT_MAX_BYTES` |
| INCOMPLETE_RESULT / REPORT_INCONSISTENT | 422 | Internal API: complete without the required uploads, or a report that does not match the stored STL |

Job failure codes (in `error.code` of a job, not HTTP errors): `LEASE_EXPIRED` (worker stopped responding), `STAGE_TIMEOUT`, `WORKER_ERROR`, `DOWNLOAD_FAILED`, `INPUT_GONE`, `INPUT_INTEGRITY`, `ADAPTER_REJECTED`, `RAW_MESH_MISSING`, `RAW_MESH_INVALID`, `PROVENANCE_MISMATCH`, `PRINT_GATE_FAILED`. A job that expires in a queue has `QUEUE_TIMEOUT`.

Routing outcomes are not errors: the preview always answers 200 with an `outcome` and reason codes (see `AI_ENGINE_REGISTRY.md`, "Routing rules").
