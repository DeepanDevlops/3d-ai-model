# Security (baseline — controls planned per phase)

## Threat surface
Untrusted images (parser exploits, decompression bombs), untrusted model output meshes, cross-tenant access, signed-URL leakage, credential theft, abuse of GPU spend, third-party model licence violations.

## Controls
| Control | Requirement IDs | Phase |
|---|---|---|
| Workspace-scoped repositories. 404 for foreign resources. Server-side authz only. | FR-002, SEC-01 | 2 |
| Secure password hashing, session revocation, rate-limited auth endpoints | FR-001, SEC-05 | 2 |
| Audit log for security-sensitive and admin actions | FR-018 | 2+ |
| Upload: size limit, magic bytes, decode, pixel limit (decompression bomb), metadata strip, EXIF orientation | IN-01, SEC-02 | 3 |
| Server-generated object keys. Short-lived signed URLs. No public buckets. | SEC-03 | 3 |
| Workers isolated, with no broad DB creds and scoped service identity | SEC-04 | 4B/5 |
| Quotas, concurrency caps, rate limits on generation | SEC-05, NFR-10 | 4B/11 |
| Model licence gating in registry and router | SEC-09, ENG-04 | 4 |
| Stable error codes. No stack traces to users. | SEC-10 | 1+ |
| Secrets only from env/secret manager. `.gitignore` blocks `.env`, weights and meshes. | MP §12 | 0 (gitignore), 1 |
| Retention and deletion workflow | SEC-08, D-19 | 3, 11 |

## Agent rules
Claude Code must not change model licences, security boundaries or retention policy without explicit user review (PRD §15.1).

## Phase 2 state
- **Tenant isolation (SEC-01, FR-002): PASS.** `apps/api/tests/test_tenant_isolation_integration.py` sends 16 cross-tenant request types × 3 project states (active, archived, deleted). Every one returns 404, identical (body and header names) to the response for random ids. The victim's data and audit log are unchanged afterwards. A route-coverage test fails if a new id-bearing route is not added to the suite, and every non-public route must return 401 anonymously. Two deliberate code mutations (dropping the membership check, and answering 403 for foreign workspaces) were each caught by the suite (10 and 42 failures).
- Authorization is one server-side gate, `workspaces.service.require()`, driven by the permission table in `modules/workspaces/roles.py`.
- Passwords: argon2id (RFC 9106 profile, rehashed on login if parameters change), 12–128 characters. Session, email and invitation tokens: 256-bit random, stored only as SHA-256 (tested by scanning DB rows for the cookie and password).
- Sessions: opaque, revocable, 7-day absolute expiry. Logout, password reset (all sessions) and password change (other sessions) revoke them. Disabled users are locked out at once.
- CSRF: SameSite=Lax plus an Origin / Sec-Fetch-Site check (D-27).
- Enumeration resistance for accounts (D-28) and memberships (D-29), including equal hashing work on register.
- Rate limits on every unauthenticated auth endpoint, failing closed (SEC-05 partial; per-user API quotas come in Phase 11).
- Audit: 15 action types, written in the same transaction as the change. Append-only, enforced by a trigger (tested).
- The API refuses to start in production with the development mail sink (D-30).
- Known limits: rate limits trust the direct peer IP only (D-27); no MFA or social login; response timing is equalised for login and register, but not measured statistically.

## Phase 1 state
- Runtime surface: two unauthenticated health endpoints. They return component status words only (`ok`/`degraded`/`down`, "unreachable"), never connection strings or exception text. An integration test checks that DB credentials are not echoed.
- Unhandled errors return `INTERNAL_ERROR` with a request id. Stack traces stay in server logs (tested).
- Request ids from callers are accepted only if they match a strict pattern, to prevent log injection (tested).
- API docs and the OpenAPI endpoint are off in production (tested).
- `DATABASE_URL`/`REDIS_URL` are `SecretStr` and never logged. Access logs record the path without the query string.
- Workers have no DB credentials or drivers (D-22, enforced by the architecture test).
- Mock adapters cannot start in production (tested at unit and smoke level).
- Dev servers bind to 127.0.0.1 only. Compose ports bind to 127.0.0.1.
- Compose credentials are local development defaults, labelled as such. Production secrets will come from a secret manager.
- `verify.sh` hygiene step: no env files, keys, weights, meshes outside fixtures, or files over 5 MB would be committed.
- Not yet present: authentication, authorization, rate limiting, CORS beyond localhost (Phase 2+).
