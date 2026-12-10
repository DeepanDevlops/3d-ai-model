# Requirement Traceability Matrix

Status values: **Done** (implemented and tested), **Partial** (tested foundation exists, more work in a later phase), **Documented** (design artifact exists), **Planned** (assigned to a phase, not built), **Open** (needs a decision). As of Phase 2, accounts, workspaces and projects are implemented in the API (no web UI yet, D-34). The Partial rows are foundations that later phases extend.

Module names refer to `ARCHITECTURE.md` §2. `W-inf` is the inference worker and `W-geo` the geometry worker. Tests are planned test suites (names may be refined in their phase).

## Policies
| ID | Phase(s) | Module(s) | Planned tests | Status |
|---|---|---|---|---|
| POL-01 | 3, 7, 9, 10 | input_qa, exports, web | UI copy review; quality report contains uncertainty | Documented |
| POL-02 | 3 | input_qa | enhancement keeps original; UI compare | Planned |
| POL-03 | 4, 5, 6 | engine_registry, routing, W-inf | router never routes multi-view to single-view adapter; adapter rejects | **Partial (P1)**: contract forces single-view adapters to `max_views=1`; mock rejects >1 view (tested). Router check in Phase 4. |
| POL-04 | 1, 4B | W-inf, engine_registry | prod config rejects `is_mock` adapters | **Partial (P1)**: mock id/flag rules in AdapterMetadata; worker refuses mocks in production (unit + smoke tested). Control-plane registry check in Phase 4. |
| POL-05 | 4B, 10 | jobs, web | progress derived from stages only | Planned |
| POL-06 | 4, 10 | engine_registry, web | capability_status rendered; unsupported hidden or labelled | Planned |
| POL-07 | 8 | scenes | label_source persisted and shown | Planned |
| POL-08 | 9 | exports, web | export dialog copy; manifest present | Planned |

## Functional
| ID | Phase(s) | Module(s) | Planned tests | Status |
|---|---|---|---|---|
| FR-001 | 2 | identity | auth unit and integration; session revocation | **Done (P2)**: register, verify, login/logout, reset, change password, session list/revoke (16 integration tests). Social login is out of scope. |
| FR-002 | 2 (retest 3, 4B, 11) | all repositories | tenant isolation suite (read/update/delete/infer) | **Done for Phase 2 resources (P2)**: tenant isolation suite (read/update/delete/infer) with route coverage. Re-run in 3, 4B, 11 as resources are added. |
| FR-003 | 2 | projects | CRUD, archive, delete scheduling | **Done (P2)**: create, list (paginated), read, rename, archive/restore, delete (soft + audited). Artifact purge in Phase 3 (D-31). |
| FR-004 | 3 | assets, input_qa | upload security fixtures | Planned |
| FR-005 | 3, 6 | input_qa | role uniqueness, max 4, consistency checks | Planned |
| FR-006 | 3 | input_qa | QA fixtures: low-res, blur, dark, rotated, duplicate | Planned |
| FR-007 | 4, 7 | routing, jobs | settings validation | Planned |
| FR-008 | 4B | jobs | state machine, idempotency, cancel, retry | Planned |
| FR-009 | 5, 6 | W-inf, engine_registry | adapter contract, metadata capture | Planned |
| FR-010 | 4B (basic), 7 | W-geo | geometry fixtures | Planned |
| FR-011 | 4B, 10 | W-geo, web | preview GLB loads in viewer | Planned |
| FR-012 | 4B, 7, 9 | W-geo, exports | quality report schema and values | Planned |
| FR-013 | 4B, 9 | exports | STL reopen validation, mm scale | Planned |
| FR-014 | 10 | projects, jobs | history listing | Planned |
| FR-015 | 4B (basic), 11 | usage | ledger idempotency | Planned |
| FR-016 | 4, 4B, 11 | admin | admin authz and audit | Planned |
| FR-017 | 10 | web | in-app status | Planned |
| FR-018 | 2, 4, 11 | audit | audit events emitted | **Partial (P2)**: append-only audit for auth, membership, invitation and project actions. Admin and model actions in 4 and 11. |

## Non-functional
| ID | Phase(s) | Module(s) | Planned tests | Status |
|---|---|---|---|---|
| NFR-01 | 11 | ops | uptime monitoring | Planned |
| NFR-02 | 5, 11 | jobs, W-inf | benchmark timings recorded | Planned |
| NFR-03 | 1, 4B, 12 | api, workers | stateless API; queue scaling test | **Partial (P1)**: API is stateless; workers are separate processes. Queue scaling later. |
| NFR-04 | 2, 4B, 11 | db, storage | backup/restore test | Planned |
| NFR-05 | 2, 3, 11, 12 | all | security tests | **Partial (P2)**: argon2id, hashed tokens, CSRF guard, enumeration resistance, security tests. Upload hardening in 3. |
| NFR-06 | 3, 11 | assets | deletion workflow | Planned |
| NFR-07 | 1, 11 | all | log schema test; metrics present | **Partial (P1)**: JSON logs with request ids in all services (tested). Metrics and traces in Phase 11. |
| NFR-08 | 1+ | all | CI lint, types, contract diff | **Partial (P1–P2)**: typed contracts with drift checks, strict mypy/tsc, CI, regression script. Alembic migrations with round-trip and drift tests (P2). |
| NFR-09 | 1, 5 | workers | same container contract local/remote | Planned: app container images not built yet (Phase 1 runs services natively; compose covers DB/Redis only). |
| NFR-10 | 4B, 11 | usage, jobs | quota and cap tests | Planned |
| NFR-11 | 10 | web | keyboard/a11y/responsive E2E | Planned |

## Input, engines, purposes, assembly
| ID | Phase(s) | Module(s) | Planned tests | Status |
|---|---|---|---|---|
| IN-01 | 3 | assets, input_qa | magic bytes, bomb, EXIF | Planned |
| IN-02 | 3 | input_qa | QA fixtures | Planned |
| IN-03 | 3 | input_qa | explicit roles required | Planned |
| IN-04 | 3, 6 | input_qa | mirrored/mixed fixtures | Planned |
| IN-05 | 3, 4 | input_qa, routing | input-class routing table | Planned |
| IN-06 | 3 | input_qa | UNKNOWN when no classifier | Planned |
| IN-07 | 3, 4 | input_qa, routing | NEED_MORE_INPUT path | Planned |
| IN-08 | 3 | input_qa | blocking errors cannot be overridden | Planned |
| ENG-01 | 1 (interface), 5 | W-inf | contract tests | **Partial (P1)**: adapter Protocol + mock implementation tested. First real adapter in Phase 5. |
| ENG-02 | 4 | engine_registry | schema tests | Documented |
| ENG-03 | 4 | routing | table-driven router tests | Documented |
| ENG-04 | 4 | routing | disabled/unapproved never chosen | Planned |
| ENG-05 | 4, 10 | routing, web | manual choice validated server-side | Planned |
| ENG-06 | 4, 11 | admin, engine_registry | audit and deprecation tests | Planned |
| ENG-07 | 5 | W-inf | metadata completeness | Planned |
| ENG-08 | 5 | W-inf, infra | no weights in repo (CI check) | Planned |
| PUR-01 | 4B, 7, 9 | W-geo, exports | print profile tests | Planned |
| PUR-02 | 9+ | W-geo | — | Planned (not MVP) |
| PUR-03 | 9+ | W-geo | — | Planned (not MVP) |
| PUR-04 | 9+ | W-geo | — | Planned (not MVP) |
| PUR-05 | 9+ | W-geo | — | Open (D-14) |
| PUR-06 | 8, 9 | scenes | — | Planned |
| STR-01 | 4, 4B | routing, scenes | — | Planned |
| STR-02 | 8 | scenes | — | Planned |
| STR-03 | 8 | scenes | — | Planned |
| STR-04 | later | scenes | — | Planned (unsupported until built) |
| ASM-01 | 8 | scenes, contracts | schema round-trip | Documented |
| ASM-02 | 8, 10 | scenes, web | edit ops tests | Planned |
| ASM-03 | 8 | scenes | reparent keeps world transform | Planned |
| ASM-04 | 8 | scenes | no auto tolerance without profile | Planned |

## Geometry, export, quality
| ID | Phase(s) | Module(s) | Planned tests | Status |
|---|---|---|---|---|
| GEO-01 | 4B, 7 | W-geo, assets | raw immutability | Planned |
| GEO-02 | 7 | W-geo | per-stage fixtures | Planned |
| GEO-03 | 7 | W-geo | preset tests | Planned |
| GEO-04 | 7 | W-geo | tolerance failure test | Planned |
| GEO-05 | 7, 10 | W-geo, web | scaling accuracy | Planned |
| STL-01 | 4B | exports | parse check | Planned |
| STL-02 | 4B | exports | bounds vs requested mm | Planned |
| STL-03 | 4B, 7 | W-geo | normals/degenerate fixtures | Planned |
| STL-04 | 4B, 7 | W-geo | open/non-manifold fixtures | Planned |
| STL-05 | 4B, 9 | exports | strict gate blocks or warns | Planned |
| STL-06 | 4B | exports | limit tests | Planned |
| STL-07 | 4B | exports, assets | metadata stored | Planned |
| EXP-01 | 4B, 9 | exports | — | Planned |
| EXP-02 | 9 | exports | per-part plus manifest | Planned |
| EXP-03 | 4B, 9 | exports | independent reopen | Planned |
| EXP-04 | 9+ | exports | GLB in viewer | Planned |
| QR-01 | 4B, 7, 9 | W-geo | report schema | Planned |

## Jobs
| ID | Phase(s) | Module(s) | Planned tests | Status |
|---|---|---|---|---|
| JOB-01 | 4B | jobs | every transition, illegal transitions rejected | Documented |
| JOB-02 | 4B | jobs, workers | duplicate delivery | Planned |
| JOB-03 | 4B | jobs | lease expiry reclaim (worker crash sim) | Planned |
| JOB-04 | 4B | jobs | backoff, no retry on deterministic | Planned |
| JOB-05 | 4B | jobs, admin | DLQ | Planned |
| JOB-06 | 4B | jobs | safe message vs diagnostics | Planned |
| JOB-07 | 4B | jobs, workers | cancel at checkpoint | Planned |
| JOB-08 | 4B, 5 | jobs | geometry retry reuses raw | Planned |
| JOB-09 | 4B, 11 | jobs, usage | no double charge | Planned |
| JOB-10 | 4B, 11 | jobs | caps and stale cleanup | Planned |

## Security, UX, ops, benchmark, docs
| ID | Phase(s) | Module(s) | Planned tests | Status |
|---|---|---|---|---|
| SEC-01 | 2 | all | tenant suite | **Done for Phase 2 resources (P2)**: 404 indistinguishable from missing, proven by the tenant suite plus 2 mutation checks. |
| SEC-02 | 3 | input_qa, workers | upload fixtures | Planned |
| SEC-03 | 3 | assets | signed URL expiry | Planned |
| SEC-04 | 4B, 5 | workers | worker has no DB creds | Planned |
| SEC-05 | 2, 11 | api | rate limits | **Partial (P2)**: auth rate limits (fail closed), session revocation. Generation quotas in 4B/11. |
| SEC-06 | 3, 11 | web, legal | rights confirmation required | Planned |
| SEC-07 | 11 | policy | — | Planned |
| SEC-08 | 3, 11 | assets | deletion workflow | Open (D-19) |
| SEC-09 | 4, 5, 6 | engine_registry | licence gate | Documented (D-17) |
| SEC-10 | 1+ | api | error format test | **Done for current endpoints (P1)**: error envelope, no stack traces, safe request ids (tested). Applies to every new endpoint. |
| UX-01 | 2–10 | web | E2E per screen | Planned |
| UX-02 | 4B, 10 | web | status mapping | Documented (D-03) |
| UX-03 | 4B, 10 | web | refresh during job | Planned |
| UX-04 | 10 | web | viewer E2E | Planned |
| UX-05 | 7, 10 | web, jobs | rerun without re-inference | Planned |
| UX-06 | 4, 10 | web | capability labels | Planned |
| OPS-01 | 0, 1, 5 | infra | — | **Partial (P1)**: full dev and test loop runs on the M1 with no GPU (verified clean checkout). |
| OPS-02 | all | — | — | Documented |
| OPS-03 | 11 | usage | ledger tests | Planned |
| OPS-04 | — | usage | — | Documented (D-11) |
| OPS-05 | 11 | admin | — | Planned |
| OPS-06 | 11 | ops | — | Planned |
| OPS-07 | 11 | ops | — | Planned |
| OPS-08 | 12 | infra | — | Documented |
| BEN-01 | 5 | tests/benchmark | dataset manifest with rights | Planned |
| BEN-02 | 5, 6, 7 | tests/benchmark | — | Planned |
| BEN-03 | 5 | tests/benchmark | — | Planned |
| BEN-04 | 5, 11 | — | — | Planned |
| DOC-01 | 0+ | docs | `scripts/verify_phase0.sh` | **Done** (Phase 0 set) |
| DOC-02 | each | docs | phase report review | Planned |
