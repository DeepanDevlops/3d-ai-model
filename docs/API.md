# API (planned contract — not implemented)

Status: design baseline from PRD §10. The real contract will be the generated OpenAPI document in `packages/contracts` from Phase 1 on. This file then explains the conventions and links to it.

## Conventions
- All public endpoints use the `/api/v1` prefix.
- Auth: session cookie (HttpOnly, Secure, SameSite) for the web app. The mechanism is finalized and verified in Phase 2.
- Ownership is checked on every request. A resource in another workspace returns **404**, not 403, so its existence cannot be inferred (PB Ph2).
- Errors: `{ "error": { "code": "STABLE_CODE", "message": "user-safe text", "request_id": "..." } }`. No stack traces.
- Pagination: `?limit=&cursor=` returning `next_cursor`.
- Job creation needs the `Idempotency-Key` header.
- Rate limits apply on upload and job creation.
- Client-supplied object keys are never accepted.

## Endpoints (from PRD §10, with phase)
| Method | Path | Purpose | Phase |
|---|---|---|---|
| GET | /api/v1/health | Liveness/readiness | 1 |
| POST | /api/v1/auth/register, /login, /logout, /verify-email, /password-reset | Account | 2 |
| GET/DELETE | /api/v1/auth/sessions | List/revoke sessions | 2 |
| POST | /api/v1/projects | Create project | 2 |
| GET | /api/v1/projects | List (paginated) | 2 |
| GET/PATCH | /api/v1/projects/{id} | Read/rename/archive | 2 |
| DELETE | /api/v1/projects/{id} | Delete and schedule artifact deletion | 2 (artifact part 3) |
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
