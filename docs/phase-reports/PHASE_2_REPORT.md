# Phase 2 Report — Identity, workspaces, projects and tenant isolation

Date: 2026-12-10. Started on the user's approval ("Yes, start Phase 2") after the Phase 1 PASS.

## Scope completed
Playbook Phase 2: email/password authentication with secure hashing, a development mail sink for verification and reset, owner/admin/member workspace roles enforced server-side, project create/list/read/rename/archive/delete, PostgreSQL migrations and constraints, and an audit log for security-sensitive actions. As required, there is no AI inference or upload pipeline. The web UI for these features is not part of this phase (D-34).

## Requirements covered
Done for this phase's resources: FR-001, FR-002, FR-003, SEC-01. Partial: FR-018, SEC-05, NFR-05, NFR-08. See `docs/REQUIREMENT_TRACEABILITY.md`.

## Files changed
| Area | Files |
|---|---|
| Modules (new) | `apps/api/src/image2mesh_api/modules/{identity,workspaces,projects,audit}/` with `models.py`, `service.py`, `router.py`, `schemas.py`, plus `identity/{deps,passwords}.py` and `workspaces/roles.py` |
| Shared infrastructure (new) | `db.py`, `tokens.py`, `ratelimit.py`, `csrf.py`, `mail.py`, `pagination.py`, `models_registry.py` |
| Changed | `main.py` (wiring, middleware order, lifespan), `config.py` (`web_base_url`, `mail_dir`, secure cookie), `errors.py` (`AppError`, `not_found()`) |
| Migrations (new) | `apps/api/alembic.ini`, `apps/api/migrations/env.py`, `versions/0001_identity_workspaces_projects_audit.py` |
| Tests (new) | `test_tenant_isolation_integration.py`, `test_auth_integration.py`, `test_workspaces_projects_integration.py`, `test_migrations_integration.py`, `test_security_units.py`, helpers `apiclient.py`, `dbtools.py`; extended `tests/architecture/test_boundaries.py` |
| Scripts | `scripts/smoke_auth.py` (new); `verify.sh` (migrations in mypy, smoke migrates a fresh DB and runs the auth flow); `dev.sh migrate` |
| Config | `.env.example` (`WEB_BASE_URL`, `MAIL_DIR`), `.gitignore` (`.devmail/`, `*.egg-info/`), `pyproject.toml` (ruff `max-args = 8`), `apps/api/pyproject.toml` (3 dependencies) |
| Contracts | `packages/contracts/openapi/api-v1.json` regenerated: 22 paths (2 before) |
| Docs | DATABASE (data model, rewritten), API, SECURITY, TROUBLESHOOTING (runbook), TESTING, DEVELOPMENT_SETUP, ARCHITECTURE §10, DECISIONS D-26…D-34, REQUIREMENT_TRACEABILITY, IMPLEMENTATION_PLAN, README, CLAUDE.md, CHANGELOG |

## Architecture / API / schema changes
- Four control-plane modules. Modules use each other only through `service`, `deps`, `roles` and `schemas`; the architecture test enforces this and caught one real violation during the phase, which was fixed.
- One authorization gate, `workspaces.service.require(workspace, user, action)`. A non-member gets 404 and a member without the permission gets 403. The permission table is in `roles.py`.
- Per-request `UnitOfWork`: handlers commit explicitly, and mail is sent only after commit.
- 20 new endpoints (listed in `docs/API.md`). Schema: 8 tables with CHECK, unique, partial-unique and foreign-key constraints, plus an append-only trigger (`docs/DATABASE.md`).

## Dependencies added (checked on PyPI 2026-12-10, all MIT)
| Package | Version | Why |
|---|---|---|
| SQLAlchemy | 2.0.59 | ORM and DB access. 2.1.10 is newer but requires Python ≥3.11; this project is on 3.10. |
| Alembic | 1.20.1 | Migrations (D-33) |
| argon2-cffi | 25.1.0 | argon2id password hashing |

No paid services and no new web dependencies.

## Commands executed (key)
```bash
bash scripts/verify.sh                                  # baseline before changes: PASS 14/14
.venv/bin/pip install sqlalchemy==2.0.59 alembic==1.20.1 argon2-cffi==25.1.0
alembic revision --autogenerate --rev-id 0001 ...       # against an empty scratch DB, then reviewed and edited
alembic upgrade head && alembic check                   # "No new upgrade operations detected."
pytest apps/api/tests/test_tenant_isolation_integration.py   # plus the two mutation runs below
python scripts/export_openapi.py && python scripts/export_schemas.py
bash scripts/dev.sh migrate                             # dev DB at revision 0001
# clean checkout: copy only git-visible files to scratch, then:
bash scripts/dev-setup.sh && bash scripts/verify.sh     # PASS
```

## Automated tests (final clean-checkout run)
```
PASS  Phase 0 documentation gate
PASS  Python format (ruff)
PASS  Python lint (ruff)
PASS  Python types (mypy --strict)          sources, tests, migrations, scripts (73 files)
PASS  Contracts and OpenAPI drift
PASS  Python unit tests                     88 passed
PASS  Web lint (eslint)
PASS  Web types (tsc)
PASS  Web unit tests (vitest)               11 passed
PASS  Repository hygiene
PASS  Start PostgreSQL + Redis (compose)
PASS  Python integration tests              90 passed
PASS  Web production build
PASS  Smoke: API + workers + web start independently
VERIFY: PASS
migrated empty smoke database to head
auth smoke ok: register, email link, login, project create/read, CSRF refusal, logout
web page renders live status from the API
production correctly refuses mock adapter
```
The clean checkout had 155 git-visible files and no `.venv`, `node_modules`, `.env` or egg-info. Setup took 30 s.

| Suite | Tests | What it proves |
|---|---|---|
| Tenant isolation | 53 | See next section |
| Security units | 47 | argon2id, token shape and hashing, email and password validation, permission matrix, member-management rules, CSRF guard table, cursor tampering, production startup guards, mail links intact |
| Auth integration | 16 | Full flow, cookie flags, stolen cookie dies on logout, no enumeration (register, login, reset, resend), nothing stored in clear, expired and reused links, reset revokes all sessions, change keeps only the current one, session revoke incl. another user's id → 404, expiry, disabled user, rate limit with Retry-After, CSRF, garbage cookies |
| Roles and projects | 13 | Rename by role, invitation rules (member cannot invite, admin cannot invite admins, link bound to email, single use, re-invite supersedes, revoke), role changes (owner only, owner immutable), removal and leaving, single owner enforced by DB, project lifecycle with exact audit trail, member cannot delete, pagination (5 items, 3 pages, newest first, no gaps), audit trigger blocks UPDATE and DELETE |
| Migrations | 2 | Empty→head, no model/schema drift, →base (no tables or functions left), →head again; constraints reject invalid rows |

## Security / tenant isolation — PASS
**Goal (playbook):** prove User A cannot read, update, delete or infer the existence of User B's workspace and project ids.
- 16 cross-tenant request types (every id-bearing route, plus listing and creating projects in B's workspace by id), each run against B's active, archived and deleted projects: **48/48 return 404**. For each, the body (minus `request_id`) and the set of header names are **identical** to the same request with random ids that never existed.
- After every attack, B's workspace, members, invitations, projects and session count are unchanged. No audit event records an action by A in B's workspace. B's session survives A's attempts to revoke it.
- Mixing A's own workspace id with B's member or invitation ids → 404.
- A removed member loses access immediately.
- **Route coverage:** a test fails if any route with an id in its path is not in the attack list. Every non-public route returns 401 to anonymous callers.
- **Mutation check (does the suite have teeth?):** (1) removing the membership check from project lookups → **10 failures**; (2) answering 403 instead of 404 for foreign workspaces (an existence leak) → **42 failures**. Both mutations were reverted (verified with `grep -c MUTANT` = 0).

## Regression from previous phases
All Phase 0 and Phase 1 checks pass in the same run (docs gate, worker tests, heartbeats, readiness, web build and render, production refuses mock adapters). One Phase 1 test was updated: the production-docs test now passes in a mailer, because the API refuses to start in production without one (D-30).

## Defects found and fixed during the phase
| Defect | Found by | Fix |
|---|---|---|
| `workspaces` imported `identity.tokens` (module internals) | New architecture rule | `tokens.py` moved to shared infrastructure |
| The dev mail sink's quoted-printable encoding split long one-time links, so a developer copying them would fail | Smoke test (`smoke_auth.py`) | 8bit transfer encoding plus a unit test |
| `*.egg-info/` build output tracked in git since Phase 1 | `git status` | Ignored and removed from the index (files kept locally) |
| SQLAlchemy `Row.tuple()` deprecation warning | Test run | `Row._tuple()` |
| `rowcount` not typed on `Result` (mypy) | mypy | `RETURNING` and count |

## Manual verification steps
1. `bash scripts/dev.sh deps && bash scripts/dev.sh migrate && bash scripts/dev.sh api`
2. Open http://127.0.0.1:8000/api/docs and call `POST /api/v1/auth/register` with an email and a password of at least 12 characters.
3. Open the newest `.devmail/verify_email-*.eml`, copy the `token=` value and call `POST /api/v1/auth/verify-email`.
4. Call `POST /api/v1/auth/login`, then `GET /api/v1/workspaces` (shows "Personal", owner) and `POST /api/v1/projects`.
5. Register a second user in a private browser window and try `GET /api/v1/projects/<first user's project id>`. You get 404, the same as for a made-up id.

## Known limitations
- **No web UI** for sign-in, projects or invitations. Emailed links point at web routes that do not exist yet (D-34).
- **No production mail provider.** The API refuses to start with `APP_ENV=production` (D-30). Choosing one needs your approval.
- Rate limits use the direct peer IP. Behind the Next.js server or a proxy, every user would share one IP bucket. Trusted proxy handling is Phase 11 (D-27).
- No ownership transfer, workspace deletion or account deletion (D-26). `project.subject_type` is waiting on D-16 (D-32).
- Response timing is equalised for login and register, but not measured statistically.
- No MFA or social login (the PRD lists social login as "later").
- CI still has not run on GitHub (no remote).

## Final status: **PASS**
Tenant isolation passes fully, including the existence-inference check, so the playbook's condition for moving on is met. **Phase 3 (secure image upload and input intelligence) will not start until you approve it.**

### Decisions for you (none block Phase 3)
- D-30: which mail provider to use (external service, possibly paid). Needed before production, not before Phase 3.
- D-34: build the sign-in and project screens with Phase 3's upload UI (recommended), or earlier?
- Still open from before: Phase 4B insertion (D-07), primary customer and object class (D-16).
