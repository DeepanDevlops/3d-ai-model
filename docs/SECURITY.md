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

## Phase 0 state
No code and therefore no runtime attack surface. `.gitignore` already excludes secrets, weights and generated meshes.
