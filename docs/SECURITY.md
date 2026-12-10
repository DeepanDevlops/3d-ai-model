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
