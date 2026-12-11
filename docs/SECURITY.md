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

## Phase 4B state
- **Worker credentials (D-49):** one bearer token per worker kind, compared in constant time; a token works only for its own stage's internal calls and never on user routes, and session cookies never work on internal routes (tested in the tenant suite). Development tokens are built in so a fresh checkout runs, and are refused in production by the API and by each worker. Workers still hold no database credentials (D-22).
- **Leases:** every worker call after claim needs the job's current lease token (256-bit random; only its SHA-256 is stored). Expired, replaced, cancelled or forged leases get 409 and the worker drops its work, so a crashed-then-revived worker cannot overwrite a newer attempt (tested).
- **What workers can store:** only server-generated keys under the job's project; only the outputs allowed for their stage; byte-level type and size checks (`JOB_ARTIFACT_MAX_BYTES`, 200 MB) before storing. The API never parses a mesh. Input images are handed out as 5-minute signed links and checked against the recorded SHA-256 by the worker.
- **Tenant isolation:** six job routes added to the suite (now 29 request types × 3 project states); foreign jobs, results and job lists are 404 and indistinguishable from missing ones; the victim's job is unchanged after every attack. STL and preview links are signed capabilities that come only from an authorized `GET /jobs/{id}/result`.
- **Idempotency keys** are scoped to the requesting user, so keys cannot collide across users or reveal another user's job.
- **Mocks:** a job records `is_mock` from the router and the worker must report the same engine and mock flag, or the attempt fails with `PROVENANCE_MISMATCH`. The UI and the result notes say a mock produced the mesh.
- **Print safety:** an STL that fails the strict gate is never offered (no STL is written, and an uploaded one is purged).
- **Audit:** `job.created`, `job.cancelled`, `job.retried` (with `via=user|admin`). The job history (`job_events`) is append-only by trigger.

## Phase 4 state
- **Platform admins (D-43):** a separate `users.is_platform_admin` flag, unrelated to workspace roles. It can be granted or revoked only from the command line on a trusted host (`python -m image2mesh_api.admin_cli grant|revoke|list`), never over HTTP, so no web session can create another admin. Each change is audited. The flag is re-read on every request, so revocation is immediate (tested).
- **Admin routes:** anonymous → 401, signed-in non-admin → 403 `ADMIN_REQUIRED` *before* any lookup, identical for real and made-up engine ids (tested). Every engine edit is audited with actor and old/new values; stale edits are refused by revision.
- **Defence in depth for engine approval:** the service refuses to enable an engine that fails the onboarding rules, and database CHECK constraints refuse the same states even for manual SQL (tested). Code-owned capability facts (input modes, max views) cannot be edited through the API, so an admin cannot make a single-view engine claim multi-view.
- **Mocks:** refused by the worker in production (Phase 1), never synced into a production registry (retired if present), never enabled in production, and never routed in production (tested at each layer).
- **Routing preview** needs view permission on the project (added to the tenant suite: now 23 request types × 3 project states). It writes nothing. Operator-only registry state (disabled, unapproved, unverified engines) is hidden from non-admins.
- **Worker GPU capacity** comes from heartbeats in Redis. A worker's declared VRAM is trusted operator configuration; workers still hold no DB credentials (D-22). If Redis cannot be read the router answers `UNAVAILABLE`, it never guesses capacity.

## Phase 3 state
- **Untrusted image decoding is isolated (IN-01, SEC-02):** a separate `python -I` process with an empty environment (no secrets or DB URL), CPU and file-size rlimits (address-space limit on Linux only), 30 s timeout and 2 concurrent slots (D-36). Order of checks: size → magic bytes → header pixel count (decompression bomb, tested with a 400 MP PNG) → frame count → decode. Pillow's own bomb guard is set to the same limit and its warning is treated as an error.
- **Metadata:** originals are kept byte for byte (download only as attachment); normalized copies and thumbnails carry no EXIF/GPS/XMP/ICC (tested).
- **Storage (SEC-03):** server-generated keys only, validated by pattern and confined under `STORAGE_DIR` (path traversal tested); files 0600, directories 0700. Signed URLs are HMAC capabilities bound to purpose + resource + expiry; tampered, cross-resource, cross-purpose and expired links are refused (tested). The signature is checked **before** any database lookup, so an invalid link for a real resource and for a made-up one answer identically (tested). A session never substitutes for a signature. Production refuses the development signing key.
- **Download hardening:** `X-Content-Type-Options: nosniff`, `Content-Security-Policy: default-src 'none'; sandbox`, private caching; content type comes from the server, never the client.
- **Upload abuse:** per-user rate limits on upload start and completion (120/h), 8 open uploads and 4 images per project, streamed size cap (body cut off at the limit), single-use upload links.
- **Tenant isolation:** the suite now covers 22 request types × 3 project states (66 cases), plus own-project + foreign-image/upload mixes. Mutation checks: dropping the authorization gate on `GET /inputs` was caught (3 failures); allowing blocking findings to be acknowledged was caught.
- **Deletion:** removed images and deleted projects have their files purged after commit, with an audited event and a retrying maintenance command (D-41). Retention periods remain open (D-19).
- **Known limits:** no container/seccomp sandbox yet (Phase 11); RLIMIT_AS is not enforced on macOS; the PUT endpoint is not rate-limited per IP (single-use links limit it); signed links are bearer capabilities: anyone holding a valid link can use it until it expires (5–10 min).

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
