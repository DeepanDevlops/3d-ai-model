# Phase 3 Report — Secure image upload and input intelligence

Date: 2026-12-10. Started on the user's approval ("Yes, start Phase 3") after the Phase 2 PASS.
Baseline before any change: `bash scripts/verify.sh` → PASS 14/14.

## Scope completed
Playbook Phase 3, items 1–7:
1. **Upload abstraction:** signed, single-use, 10-minute upload URLs and 5-minute download URLs over a local `ObjectStore` with server-generated keys (D-35).
2. **Magic-byte and decoder validation** in an isolated subprocess, rejecting malformed, unsupported, oversized, animated and decompression-bomb files (D-36, D-37).
3. **EXIF orientation** applied to a normalized copy; the **original is preserved byte for byte**; derived copies carry no metadata.
4. **Image QA:** resolution, blur, exposure, subject occupancy and cropping, transparency, background complexity, exact and near duplicates, mirrored copies, mixed objects (heuristic, D-38).
5. **Subject analyzer interface** that returns explicit `UNKNOWN` because no model is installed.
6. **Review UI:** thumbnails, replace/remove, front/back/left/right/top/bottom labels, findings with actions, acknowledgement of advisory warnings only, confirmation (D-42).
7. **Single-image and 2–4-view modes** with explicit roles (D-39).

**Enhancement is not implemented** (it is optional in the playbook). API and UI say so (D-40).

## Requirements covered
- Done: FR-004, FR-005, FR-006, IN-01, IN-02, IN-03, IN-06, IN-08, SEC-02, SEC-03.
- Re-confirmed with the new resources: FR-002, FR-003, SEC-01.
- Partial: POL-02, IN-04, IN-05, IN-07, NFR-06, SEC-08.

See `docs/REQUIREMENT_TRACEABILITY.md`.

## Files changed
| Area | Files |
|---|---|
| New package | `packages/imaging/` (`formats.py`, `analyze.py`, `subject.py`, `sandbox.py`, tests) |
| Contracts | `packages/contracts/src/image2mesh_contracts/imaging.py` (new; version 0.2.0); schemas `image_analysis`, `image_rejection`; OpenAPI regenerated (29 paths, was 22) |
| API modules (new) | `modules/assets/` (models, service, deps, signed router), `modules/input_qa/` (models, schemas, service, router, `preflight.py` sandbox runner, `crossview.py`) |
| API shared (new) | `storage.py` (ObjectStore, LocalObjectStore, Signer), `maintenance.py` (cleanup command) |
| API changed | `config.py` (storage, signing key with production guard, limits), `main.py` (wiring, CORS PUT), `models_registry.py`, `projects/service.py` (`require_project`, purge on delete), `projects/router.py` (purge after commit) |
| Migration (new) | `versions/0002_uploads_assets_input_images.py` (4 tables) |
| Web (new) | `app/login`, `app/verify-email`, `app/projects`, `app/projects/[id]`, `components/InputReview.tsx`, `components/VerifyEmail.tsx`, `lib/api.ts`, `lib/inputs.ts` + tests; `next.config.ts` (`/api` rewrite), home page text |
| Tests | `test_inputs_integration.py`, `test_storage_units.py`, tenant suite extended, conftest (temporary storage per test, production signing key), `apiclient.py` upload helpers; `packages/imaging/tests/test_preflight.py` |
| Fixtures | `tests/fixtures/images/` (22 synthetic images, 1.6 MB, `generate.py`, README) |
| Scripts / config | `smoke_auth.py` (upload flow), `verify.sh` (imaging in mypy; smoke storage env), `dev.sh cleanup`, `dev-setup.sh`, `.env.example`, `.gitignore` (`.storage/`), `pyproject.toml` |
| Docs | **INPUT_GUIDE (new)**, API, SECURITY, DATABASE, TESTING, DEVELOPMENT_SETUP, DECISIONS D-35…D-42, REQUIREMENT_TRACEABILITY, README, CLAUDE.md, CHANGELOG |

## Architecture / API / schema changes
- `assets` owns every storage key and the upload lifecycle. `input_qa` owns images, findings and confirmation.
- `projects` → `assets` (purge) and `input_qa` → `projects`/`assets` go through `service`/`deps` only (architecture test passes). There are no cycles.
- Untrusted bytes are never decoded in the API process. `complete` runs `python -I -m image2mesh_imaging.sandbox` with an empty environment, rlimits, a timeout and a 2-slot semaphore. This is synchronous because it is bounded and light. It moves to a queued worker in Phase 4B (D-36).
- 7 new endpoints (`docs/API.md`). Two are signature-authenticated (no cookie), and the signature is checked before any lookup.
- New tables: `uploads`, `assets`, `input_images`, `input_sets`. Partial unique indexes make roles unique per project and refuse duplicate files.

## Dependencies added (checked on PyPI 2026-12-10)
| Package | Version | Licence | Why |
|---|---|---|---|
| Pillow | 12.3.0 | MIT-CMU | Decoding, EXIF transpose, resizing. 13.0.0 is newer but needs Python ≥ 3.11. |
| numpy | 2.2.6 (already used by the geometry worker) | BSD-3-Clause | QA statistics. 2.3+ needs Python ≥ 3.11. |

There are no new web dependencies, no paid services and no model weights.

## Commands executed (key)
```bash
bash scripts/verify.sh                                       # baseline: PASS 14/14
.venv/bin/pip install pillow==12.3.0 && pip install -e packages/imaging
.venv/bin/python tests/fixtures/images/generate.py           # deterministic fixtures
alembic revision --autogenerate --rev-id 0002 ...            # scratch DB at 0001, reviewed by hand
python scripts/export_schemas.py && python scripts/export_openapi.py
pytest apps/api/tests/test_tenant_isolation_integration.py   # plus the mutation runs below
bash scripts/dev.sh migrate                                  # dev DB now at 0002
bash scripts/verify.sh                                       # PASS 14/14 (output below)
```

## Automated tests (`bash scripts/verify.sh`, final run)
```
PASS  Phase 0 documentation gate
PASS  Python format (ruff)
PASS  Python lint (ruff)
PASS  Python types (mypy --strict)
PASS  Contracts and OpenAPI drift            schemas and OpenAPI up to date
PASS  Python unit tests                      130 passed
PASS  Web lint (eslint)
PASS  Web types (tsc)
PASS  Web unit tests (vitest)                19 passed
PASS  Repository hygiene
PASS  Start PostgreSQL + Redis (compose)
PASS  Python integration tests               135 passed
PASS  Web production build
PASS  Smoke: API + workers + web start independently
VERIFY: PASS
auth smoke ok: register, email link, login, project create/read, CSRF refusal, signed upload + preflight + download + confirm, logout
web page renders live status from the API
production correctly refuses mock adapter
```
**Clean checkout:** I copied only the git-visible files to an empty folder, ran `bash scripts/dev-setup.sh` (38 s), then `verify.sh`. 13/14 passed with the same counts (130 unit, 135 integration, 19 web), and the smoke ran the upload flow. The documentation gate failed only because I had also copied my local `.env` into that folder: its secrets check correctly flagged it. After removing `.env`, `scripts/verify_phase0.sh` passes. So every step passed from a clean checkout.

| Suite | Tests | What it proves |
|---|---|---|
| Preflight (`packages/imaging`) | 28 | Each fixture gives exactly its expected finding: good ×5 none; low-res, blurry, dark, small, cropped, busy, blank, rotated, transparent. Rejections: corrupt, text-as-JPEG, HEIC (with hint), 400 MP bomb, tiny, animated, oversized. Rotation applied and EXIF/ICC stripped. Mirror fingerprint. UNKNOWN subject. Every finding has an action. The sandbox works as a subprocess with an empty environment. |
| Inputs integration | 26 | Full single-image flow; original byte-identical; thumbnail 512 px WebP; download headers. Advisory warnings must be acknowledged (4 kinds). A blocking finding cannot be acknowledged or bypassed; unknown keys are refused. Invalid files are deleted and audited (6 kinds). Exact duplicates refused. Multi-view: unique roles, unlabelled view blocks, mixed-object and mirrored warnings, max 4, any change resets confirmation. Mode rules. Signed upload: tampered, wrong purpose, expired, size mismatch, single use. Size limits at start and while streaming. Signed download: tampered, cross-asset, expired. Removal deletes files and frees the role. Project deletion purges files and quarantine, with an audit count. The maintenance command expires stale uploads. Members may upload; archived projects are read-only; uploads cannot cross projects; original hash recorded. |
| Tenant isolation | 72 (was 53) | Next section |
| Storage, cross-view and security units | +14 | Key validation (8 unsafe keys incl. `..`), store round trip and 0600 permissions, signer binding (purpose, resource, expiry, key), cross-view mode rules and stable keys, production refuses the dev signing key |
| Web logic | +8 | Issue grouping, available roles, blocking issues never acknowledgeable, file precheck, error envelope parsing, 3-step upload with `credentials: "omit"` on the signed PUT, stops on rejection |

## Security / tenant isolation — PASS
- **22 cross-tenant request types × 3 project states = 66 cases, all 404.** That is the previous 16 types plus upload start, upload complete, inputs read, relabel, remove and confirm. Each response is identical (body without `request_id`, and header names) to the response for random ids.
- After all attacks, the victim's inputs summary is unchanged (as are the other snapshots), and no audit event records an action by the attacker.
- **Mixed ids:** the attacker's own project combined with the victim's image id (relabel, remove) or upload id (complete) → 404.
- **Signed routes:** with a forged signature, the victim's real asset/upload and a random id answer **identically (403)**. This holds for an anonymous caller, the attacker and the owner, so a session never replaces a signature. Without any signature the answer is 422.
- **Route coverage:** every new route is classified, either as id-bearing (in the attack list) or as signed (separate test). All non-public, non-signed routes return 401 anonymously.
- **Mutation checks:**
  1. Replacing the authorization gate in `GET /inputs` with a plain lookup → **3 failures** in the tenant suite.
  2. Letting blocking findings be acknowledged → **1 failure** (`test_blocking_issue_cannot_be_overridden`).
  Both were reverted, and the file was compared with its backup (`diff` clean).

## Playbook verification list
| Item | Result |
|---|---|
| Good, low-resolution, blurry, dark, rotated, corrupt, oversized, duplicate, mixed-view examples | PASS (fixtures + preflight and integration tests above) |
| Upload authorization, signed URL expiry, file cleanup, tenant isolation | PASS |
| Warnings are actionable; only safe advisory warnings can be overridden | PASS (every finding has an action, tested; blocking override refused, tested + mutation) |
| Previous phase regression tests | PASS (all Phase 0–2 checks in the same run) |
| INPUT_GUIDE, API, SECURITY, fixtures, CHANGELOG updated | Done |

## Manual browser check (built-in browser, dev servers, test account)
- I seeded a throwaway local account and 3 photos (front, blurry back, unlabelled mirrored copy) through the web's `/api` proxy, then signed in through `/login`.
- `/projects` → project → review page. The thumbnails load from signed API URLs. The page showed:
  - per-image findings ("Warning: image 3 looks like a mirror image of the front view…", blurry, "Must fix: image 3 has no view label");
  - label menus offering only free roles;
  - the counter "1 problem(s) must be fixed. 2 warning(s) need your acknowledgement."
- **Confirm** while blocked showed the server message "1 blocking problem(s) must be fixed first: VIEW_ROLE_MISSING."
- Labelling image 3 `left` cleared the blocking finding. Ticking both warnings and confirming → "Status: Confirmed".
- **Cross-origin browser upload:** from the page origin (`localhost:3000`) to the signed URL on `localhost:8000` with `credentials: "omit"`: start 201 → PUT 204 → complete 201. The set went back to draft, with LOW_RESOLUTION and VIEWS_NEARLY_IDENTICAL raised as expected.
- Server logs: no errors, no 403/500.
- Not exercised by hand: the native file picker. Its code path is covered by the vitest test of `uploadImage` and by the browser PUT above.

## Defects found and fixed during the phase
| Defect | Found by | Fix |
|---|---|---|
| Plain Laplacian variance flagged dark and small-subject photos as blurry | Fixture calibration | Contrast-normalised sharpness measured on the subject area |
| The synthetic figurine was symmetric, so mirror and near-duplicate checks were meaningless on fixtures | Calibration table | Asymmetric "arm" feature added to the fixtures |
| Three production-settings unit tests broke once the dev signing key was refused in production | verify run | Tests use a throwaway production key; new test for the refusal |
| React lint: state set synchronously in effects | eslint | Effects fetch and apply results asynchronously with a cancel flag |
| `mypy` could not resolve the new package path | mypy | `packages/imaging/src` added to `mypy_path` and to `verify.sh` |

## Known limitations
- **QA thresholds come from synthetic fixtures only.** They must be recalibrated on real photos (BEN-01) before anyone relies on them. The checks are heuristics, not ML (D-38). The mirror and mixed-object checks are low-confidence and advisory.
- **Subject class is always UNKNOWN.** No classifier is installed (IN-06).
- **No enhancement** (D-40).
- **Sandbox:** process-level isolation only. RLIMIT_AS is not enforced on macOS. Container/seccomp hardening is Phase 11.
- **Preflight runs inside the `complete` request** (bounded at 30 s, 2 at a time). It moves to a worker queue in Phase 4B.
- **Rate limiting behind the web proxy:** requests through Next's `/api` rewrite reach the API from `127.0.0.1`, so the per-IP auth limits are shared by all web users. This makes the D-27 trusted-proxy item more pressing before any shared deployment. Per-user upload limits are unaffected.
- Signed links are bearer capabilities until they expire (5–10 min).
- Retention periods and hard deletion of rows are still open (D-19).
- The web UI is functional, not designed (Phase 10). `/reset-password` and `/invitations/accept` screens are still missing.
- **Your local `.env`** still lists only `http://localhost:3000` in `CORS_ALLOWED_ORIGINS`. If you open the web app at `http://127.0.0.1:3000`, add that origin, as `.env.example` now does, or use `localhost`.
- `next dev` generated `apps/web/AGENTS.md` (Next.js agent hints). It is left untracked for you to decide.
- CI has still not run on GitHub (no remote).

## Final status: **PASS**
All Phase 3 verification items pass, the full regression suite passes, and tenant isolation holds for every new resource. **Phase 4 (model registry and routing) will not start until you approve it.**

### Decisions for you
- **Open from this phase:** S3-compatible storage provider for later environments (D-35); retention periods (D-19); whether to add enhancement later (D-40).
- **Still open from before:** mail provider (D-30), Phase 4B insertion (D-07), primary customer and object class (D-16).
