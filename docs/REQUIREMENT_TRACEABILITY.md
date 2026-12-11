# Requirement Traceability Matrix

Status values: **Done** (implemented and tested), **Partial** (tested foundation exists, more work in a later phase), **Documented** (design artifact exists), **Planned** (assigned to a phase, not built), **Open** (needs a decision). As of Phase 3, accounts, workspaces, projects, secure image upload and input preflight are implemented, with a minimal web UI (D-42). The Partial rows are foundations that later phases extend.

Module names refer to `ARCHITECTURE.md` §2. `W-inf` is the inference worker and `W-geo` the geometry worker. Tests are planned test suites (names may be refined in their phase).

## Policies
| ID | Phase(s) | Module(s) | Planned tests | Status |
|---|---|---|---|---|
| POL-01 | 3, 7, 9, 10 | input_qa, exports, web | UI copy review; quality report contains uncertainty | Documented |
| POL-02 | 3 | input_qa | enhancement keeps original; UI compare | **Partial (P3)**: enhancement not implemented and reported as `not_available` in API and UI (D-40); originals always preserved byte for byte (tested). |
| POL-03 | 4, 5, 6 | engine_registry, routing, W-inf | router never routes multi-view to single-view adapter; adapter rejects | **Done for routing (P4)**: router never sends a multi-view request to a single-view engine and never downgrades it (`SINGLE_VIEW_ONLY`, `MULTI_VIEW_NOT_AVAILABLE`; table tests + 3,000-state invariant sweep + integration). Input modes are code-owned and not editable by admins (D-45). Adapter-side rejection since P1. |
| POL-04 | 1, 4B | W-inf, engine_registry | prod config rejects `is_mock` adapters | **Done (P4)**: worker refuses mocks in production (P1); registry sync retires mocks in production, enabling a mock in production is refused, router excludes mocks in production, DB forbids mocks claiming approval (all tested). |
| POL-05 | 4B, 10 | jobs, web | progress derived from stages only | **Done (P4B)**: the UI shows the persisted status and event history only; no percentages (`jobs.ts`, `JobPanel`). |
| POL-06 | 4, 10 | engine_registry, web | capability_status rendered; unsupported hidden or labelled | **Partial (P4)**: profiles report `experimental`/`planned` availability in API and web selector; engines carry `capability_status` and unverified engines are never routed. Result-studio rendering in Phase 10. |
| POL-07 | 8 | scenes | label_source persisted and shown | Planned |
| POL-08 | 9 | exports, web | export dialog copy; manifest present | Planned |

## Functional
| ID | Phase(s) | Module(s) | Planned tests | Status |
|---|---|---|---|---|
| FR-001 | 2 | identity | auth unit and integration; session revocation | **Done (P2)**: register, verify, login/logout, reset, change password, session list/revoke (16 integration tests). Social login is out of scope. |
| FR-002 | 2 (retest 3, 4B, 11) | all repositories | tenant isolation suite (read/update/delete/infer) | **Done for Phase 2–4B resources (P4B)**: tenant suite now 29 request types × 3 project states (6 job routes added), victim job unchanged after attacks, worker routes refuse sessions. Re-run in 11. |
| FR-003 | 2 | projects | CRUD, archive, delete scheduling | **Done (P3)**: create, list, read, rename, archive/restore, delete (soft + audited); stored files purged after delete (tested, D-41). |
| FR-004 | 3 | assets, input_qa | upload security fixtures | **Done (P3)**: JPEG/PNG/WebP, size/pixel/frame limits, magic bytes, sandboxed decode (`packages/imaging/tests`, `test_inputs_integration.py`). |
| FR-005 | 3, 6 | input_qa | role uniqueness, max 4, consistency checks | **Done (P3)**: explicit unique roles (DB index), max 4, single/multi modes, cross-view advisories (tested). Engine-specific view support in Phase 4/6. |
| FR-006 | 3 | input_qa | QA fixtures: low-res, blur, dark, rotated, duplicate | **Done (P3)**: low-res, blur, dark, rotated, crop, small subject, busy background, blank, duplicate fixtures (tested). Thresholds to recalibrate on BEN-01 (D-38). |
| FR-007 | 4, 7 | routing, jobs | settings validation | **Partial (P4B)**: purpose/structure validated (P4); job settings (`longest_dimension_mm` 1–1000) validated by the contract. More settings in 7. |
| FR-008 | 4B | jobs | state machine, idempotency, cancel, retry | **Done (P4B)**: state machine as data with every pair tested (`test_job_state.py`); idempotent create (same key → same job, different body → 409); cancel; retry from the failed stage (test_jobs_integration.py). |
| FR-009 | 5, 6 | W-inf, engine_registry | adapter contract, metadata capture | Planned |
| FR-010 | 4B (basic), 7 | W-geo | geometry fixtures | **Done, basic (P4B)**: mock raw mesh → recorded repairs → scaled print mesh (`pipeline.py`, `test_pipeline.py`, test_jobs_integration.py). Fuller processing in 7. |
| FR-011 | 4B, 10 | W-geo, web | preview GLB loads in viewer | **Done, basic (P4B)**: GLB preview exported by geometry, served by signed link, shown with three.js (`MeshViewer`). Viewer polish in 10. |
| FR-012 | 4B, 7, 9 | W-geo, exports | quality report schema and values | **Done, basic (P4B)**: `QualityReport` contract (checks with pass/warn/fail, measurements, repairs, checksum), stored per job, shown in the UI. No overall score. Extended in 7/9. |
| FR-013 | 4B, 9 | exports | STL reopen validation, mm scale | **Done (P4B)**: binary STL in mm, reopened by an independent `struct` reader in the worker, and again in the acceptance test and the smoke run (test_jobs_integration.py, `test_pipeline.py`). |
| FR-014 | 10 | projects, jobs | history listing | Planned |
| FR-015 | 4B (basic), 11 | usage | ledger idempotency | Planned |
| FR-016 | 4, 4B, 11 | admin | admin authz and audit | **Partial (P4B)**: engine admin (P4); dead-letter list and admin retry with audit (P4B). Fuller admin in 11. |
| FR-017 | 10 | web | in-app status | Planned |
| FR-018 | 2, 4, 11 | audit | audit events emitted | **Partial (P4)**: append-only audit for auth, membership, invitation, project, input and now engine registry (`engine.*`) and platform-admin (`platform_admin.*`) actions with old/new values. Ops actions in 11. |

## Non-functional
| ID | Phase(s) | Module(s) | Planned tests | Status |
|---|---|---|---|---|
| NFR-01 | 11 | ops | uptime monitoring | Planned |
| NFR-02 | 5, 11 | jobs, W-inf | benchmark timings recorded | Planned |
| NFR-03 | 1, 4B, 12 | api, workers | stateless API; queue scaling test | **Partial (P4B)**: stateless API; workers scale by running more processes on the same Redis lists; claims are serialised by row locks. Load test in 12. |
| NFR-04 | 2, 4B, 11 | db, storage | backup/restore test | Planned |
| NFR-05 | 2, 3, 11, 12 | all | security tests | **Partial (P2)**: argon2id, hashed tokens, CSRF guard, enumeration resistance, security tests. Upload hardening in 3. |
| NFR-06 | 3, 11 | assets | deletion workflow | **Partial (P3)**: image removal and project deletion purge stored files (tested), retried by `maintenance cleanup`. Retention periods open (D-19). |
| NFR-07 | 1, 11 | all | log schema test; metrics present | **Partial (P1)**: JSON logs with request ids in all services (tested). Metrics and traces in Phase 11. |
| NFR-08 | 1+ | all | CI lint, types, contract diff | **Partial (P1–P2)**: typed contracts with drift checks, strict mypy/tsc, CI, regression script. Alembic migrations with round-trip and drift tests (P2). |
| NFR-09 | 1, 5 | workers | same container contract local/remote | Planned: app container images not built yet (Phase 1 runs services natively; compose covers DB/Redis only). |
| NFR-10 | 4B, 11 | usage, jobs | quota and cap tests | Planned |
| NFR-11 | 10 | web | keyboard/a11y/responsive E2E | Planned |

## Input, engines, purposes, assembly
| ID | Phase(s) | Module(s) | Planned tests | Status |
|---|---|---|---|---|
| IN-01 | 3 | assets, input_qa | magic bytes, bomb, EXIF | **Done (P3)**: magic bytes, decoded dimensions, size and bomb limits, metadata stripped from derived copies, EXIF orientation normalized, original kept (tested). |
| IN-02 | 3 | input_qa | QA fixtures | **Done (P3)**: resolution, blur, exposure, occupancy/crop, transparency, background complexity, duplicates (tested). Heuristic, not ML (D-38). |
| IN-03 | 3 | input_qa | explicit roles required | **Done (P3)**: roles required in multi-view mode, never inferred from order, unique per project (tested). |
| IN-04 | 3, 6 | input_qa | mirrored/mixed fixtures | **Partial (P3)**: advisory mirrored-copy and different-object checks (tested on fixtures, low confidence). Geometry-level consistency in Phase 6. |
| IN-05 | 3, 4 | input_qa, routing | input-class routing table | **Partial (P3)**: input mode (single/multi) recorded with confirmation; routing table in Phase 4. |
| IN-06 | 3 | input_qa | UNKNOWN when no classifier | **Done (P3)**: `SubjectAnalyzer` interface; no classifier installed → `UNKNOWN` with no confidence (tested). |
| IN-07 | 3, 4 | input_qa, routing | NEED_MORE_INPUT path | **Partial (P3)**: blocking findings and confirmation state exist before any job; Phase 4 must refuse jobs on unconfirmed inputs. |
| IN-08 | 3 | input_qa | blocking errors cannot be overridden | **Done (P3)**: only advisory findings can be acknowledged; blocking ones are refused (tested, plus a mutation check). |
| ENG-01 | 1 (interface), 5 | W-inf | contract tests | **Partial (P5)**: TRELLIS adapter implemented behind the contract (validate, estimate, generate, normalize, metadata) and tested with a fake runtime; not yet run on a GPU. |
| ENG-02 | 4 | engine_registry | schema tests | **Done (P4)**: `engines` table with all PB registry fields (plus structures, accepted view roles, in_catalog, revision), DB CHECK constraints, catalogue sync (tested). |
| ENG-03 | 4 | routing | table-driven router tests | **Done (P4)**: table-driven router tests across all purposes × structures, view counts, poor quality, unknown category, no GPU, licence-blocked, disabled, mock-in-production (`test_routing_policy.py`, 71 tests). |
| ENG-04 | 4 | routing | disabled/unapproved never chosen | **Done (P4)**: randomised invariant sweep (3,000 registry states) plus DB constraints and service checks: disabled, unapproved, unverified, unimplemented or retired engines are never chosen or enabled. |
| ENG-05 | 4, 10 | routing, web | manual choice validated server-side | **Partial (P4)**: `preferred_model_id` only reorders eligible engines; an ineligible choice is explained, never honoured (tested). Web manual choice UI in Phase 10. |
| ENG-06 | 4, 11 | admin, engine_registry | audit and deprecation tests | **Partial (P4)**: every admin edit audited with actor and old/new values; catalogue changes disable and audit; retired engines audited. Deprecation workflow beyond retirement in 11. |
| ENG-07 | 5 | W-inf | metadata completeness | **Partial (P5)**: provenance (code/checkpoint revision, checkpoint hash, licence, seed, runtime, VRAM peak, input and raw-output hashes) reported, cross-checked by the API and stored on the job (tested). Real values pending the GPU run. |
| ENG-08 | 5 | W-inf, infra | no weights in repo (CI check) | **Partial (P5)**: weights fetched at runtime from the pinned HF revision; repository hygiene check in verify.sh. |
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
| GEO-01 | 4B, 7 | W-geo, assets | raw immutability | **Done (P4B)**: raw OBJ stored unchanged as `raw_mesh`; repairs run on a copy and are listed; the pipeline test checks the input arrays are untouched (test_jobs_integration.py). |
| GEO-02 | 7 | W-geo | per-stage fixtures | Planned |
| GEO-03 | 7 | W-geo | preset tests | Planned |
| GEO-04 | 7 | W-geo | tolerance failure test | Planned |
| GEO-05 | 7, 10 | W-geo, web | scaling accuracy | Planned |
| STL-01 | 4B | exports | parse check | **Done (P4B)**: independent reader refuses empty, truncated or mis-sized files; gate needs ≥ 1 triangle. |
| STL-02 | 4B | exports | bounds vs requested mm | **Done (P4B)**: longest side within 0.5 % of the request; bounds finite and non-zero; reopen bounds within 0.001 mm. |
| STL-03 | 4B, 7 | W-geo | normals/degenerate fixtures | **Done (P4B)**: zero-area and duplicate triangles removed and counted; winding fixed and recorded; fixtures in `test_pipeline.py`. |
| STL-04 | 4B, 7 | W-geo | open/non-manifold fixtures | **Done (P4B)**: watertight and consistent winding are fail-level; extra shells are a warning; open-mesh fixture fails the gate. |
| STL-05 | 4B, 9 | exports | strict gate blocks or warns | **Done (P4B)**: a failed gate writes no STL, the job fails with `PRINT_GATE_FAILED`, no download is offered, retry refused (test_jobs_integration.py). |
| STL-06 | 4B | exports | limit tests | **Done (P4B)**: ≤ 2 M triangles and STL ≤ 200 MB in the gate; artifact uploads capped at `JOB_ARTIFACT_MAX_BYTES`. |
| STL-07 | 4B | exports, assets | metadata stored | **Done (P4B)**: SHA-256, size, units, gate id, geometry/trimesh version and job id stored with the report and asset. |
| EXP-01 | 4B, 9 | exports | — | Planned |
| EXP-02 | 9 | exports | per-part plus manifest | Planned |
| EXP-03 | 4B, 9 | exports | independent reopen | **Done (P4B)**: see FR-013. |
| EXP-04 | 9+ | exports | GLB in viewer | Planned |
| QR-01 | 4B, 7, 9 | W-geo | report schema | **Done, basic (P4B)**: see FR-012. |

## Jobs
| ID | Phase(s) | Module(s) | Planned tests | Status |
|---|---|---|---|---|
| JOB-01 | 4B | jobs | every transition, illegal transitions rejected | **Done (P4B)**: `test_job_state.py` checks every (from, to) pair; the API refuses illegal steps. |
| JOB-02 | 4B | jobs, workers | duplicate delivery | **Done (P4B)**: duplicate dispatch is refused at claim; lost dispatch re-sent by the sweeper (test_jobs_integration.py). |
| JOB-03 | 4B | jobs | lease expiry reclaim (worker crash sim) | **Done (P4B)**: crashed worker simulated (claim, no heartbeat, lease runs out) → sweeper requeues → stale worker gets `LEASE_LOST` → job succeeds (test_jobs_integration.py). |
| JOB-04 | 4B | jobs | backoff, no retry on deterministic | **Done (P4B)**: exponential backoff with jitter; non-retryable failures go straight to FAILED; user retry refused when it cannot change the result. |
| JOB-05 | 4B | jobs, admin | DLQ | **Done (P4B)**: attempts exhausted → FAILED + dead-lettered; admin list and retry (audited) (test_jobs_integration.py). |
| JOB-06 | 4B | jobs | safe message vs diagnostics | **Done (P4B)**: workers send a stable code and a user-safe message; crashes are reported as `WORKER_ERROR` without internals (`test_job_client.py`). |
| JOB-07 | 4B | jobs, workers | cancel at checkpoint | **Done (P4B)**: cancel releases the lease; the worker's next heartbeat or result gets `JOB_NOT_ACTIVE` and it drops the work (test_jobs_integration.py). |
| JOB-08 | 4B, 5 | jobs | geometry retry reuses raw | **Done (P4B)**: a geometry retry reads the stored raw mesh; inference is not repeated. |
| JOB-09 | 4B, 11 | jobs, usage | no double charge | Planned |
| JOB-10 | 4B, 11 | jobs | caps and stale cleanup | **Partial (P4B)**: 3 active jobs per workspace, 2 h per stage, 24 h queue expiry, sweeper (test_jobs_integration.py). Usage caps in 11. |

## Security, UX, ops, benchmark, docs
| ID | Phase(s) | Module(s) | Planned tests | Status |
|---|---|---|---|---|
| SEC-01 | 2 | all | tenant suite | **Done for Phase 2–3 resources (P3)**: 404 indistinguishable from missing for projects, inputs and uploads; mutation checks in P2 and P3. |
| SEC-02 | 3 | input_qa, workers | upload fixtures | **Done (P3)**: isolated subprocess, empty env, rlimits, timeout, concurrency cap (D-36). Container sandbox in Phase 11. |
| SEC-03 | 3 | assets | signed URL expiry | **Done (P3)**: server-generated keys, HMAC signed URLs with expiry, single-use uploads, uniform refusal (tested). |
| SEC-04 | 4B, 5 | workers | worker has no DB creds | **Done (P4B)**: workers use only Redis and the internal API with a per-kind token (D-49); architecture test forbids DB imports. |
| SEC-05 | 2, 11 | api | rate limits | **Partial (P2)**: auth rate limits (fail closed), session revocation. Generation quotas in 4B/11. |
| SEC-06 | 3, 11 | web, legal | rights confirmation required | Planned |
| SEC-07 | 11 | policy | — | Planned |
| SEC-08 | 3, 11 | assets | deletion workflow | **Partial (P3)**: purge on delete implemented (D-41); retention policy **Open** (D-19). |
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
| BEN-03 | 5 | tests/benchmark | — | **Partial (P5)**: fixed-input repeat benchmark (`image2mesh_inference.benchmark`) tested on the mock; GPU run pending. |
| BEN-04 | 5, 11 | — | — | Planned |
| DOC-01 | 0+ | docs | `scripts/verify_phase0.sh` | **Done** (Phase 0 set) |
| DOC-02 | each | docs | phase report review | Planned |
