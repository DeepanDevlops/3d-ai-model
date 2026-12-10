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
| DELETE | /api/v1/projects/{id} | 202 `deletion_scheduled` (owner/admin). Hidden immediately and audited; artifact purge in Phase 3 (D-31) (**implemented**) | 2 (artifact part 3) |
| POST | /api/v1/projects/{id}/uploads | Request upload authorization | 3 |
| POST | /api/v1/projects/{id}/views | Register view and role | 3 |
| POST | /api/v1/projects/{id}/preflight | Input QA | 3 |
| POST | /api/v1/projects/{id}/route-preview | Router explanation without starting a job | 4 |
| POST | /api/v1/projects/{id}/jobs | Create job (idempotent) | 4B |
| GET | /api/v1/jobs/{id} | Status, stage history, warnings | 4B |
| POST | /api/v1/jobs/{id}/cancel | Cooperative cancel | 4B |
| POST | /api/v1/jobs/{id}/retry | Retry eligible failed job | 4B |
| GET | /api/v1/jobs/{id}/result | Result metadata and quality report | 4B |
| GET/PATCH | /api/v1/scenes/{id} | Assembly read/revise | 8 |
| POST | /api/v1/assets/{id}/download-url | Short-lived signed URL | 4B |
| GET/PATCH | /api/v1/admin/models… | Registry admin (audited) | 4 |
| GET/POST | /api/v1/admin/jobs… | Inspect, retry, dead-letter | 4B/11 |

## Internal worker API
Workers report through `/internal/v1/jobs/{id}/…` (heartbeat, stage-start, stage-result, fail). These endpoints are authenticated with a per-worker service credential and are not exposed publicly. The exact auth scheme is an ADR in Phase 4B.

## Error codes (Phase 2)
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
