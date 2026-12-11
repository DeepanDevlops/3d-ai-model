# Phase 5 Report — First real single-view adapter (TRELLIS)

Date: 2026-12-11. Approved by the user ("approve Phase 5, start it"). Integration path approved on the question card: **"Geometry-only, evaluate"** (D-54). No new dependencies in the app, no weights, no paid infrastructure.

## Verdict
**NOT PASSED YET: code complete, GPU gate pending.** Everything that can be built and tested without a GPU is done and green. The Playbook's Phase 5 verification needs real runs ("run fixed benchmark inputs repeatedly", VRAM, latency), and ADR-0010/0011 make one reproducible run on a remote ≥ 16 GB NVIDIA GPU the entry gate. That run has not happened, so `MODEL_EVALUATION.md` has no measurements and the engine stays disabled.

## Licence finding (the Playbook says stop if commercial eligibility is unclear)
TRELLIS code and weights are MIT. Its standard setup also installs nvdiffrast (NVIDIA, research/evaluation only) and two Inria-licensed rasterizers (research only). These are only used for TRELLIS's GLB texture baking and its renderers. The adapter uses the mesh output alone and never loads them. Commercial use stays `pending_legal` because three runtime pieces are still unread: the FlexiCubes fork, DINOv2 and rembg's `u2net` weights. Full table: `docs/MODEL_EVALUATION.md`.

## What was built
| PB Phase 5 requirement | Where | Status |
|---|---|---|
| One model, versioned adapter contract (validate, estimate_resources, generate, normalize_output, metadata) | `adapters/trellis.py` | Done, tested with a fake runtime |
| Separate environment for model dependencies and CUDA | `workers/inference/gpu/setup_trellis.sh`; `trellis_runtime.py` imported only on the GPU host | Done; not yet run |
| Weights fetched at runtime from an approved source, never committed | HF `snapshot_download` at the pinned revision | Done; not yet run |
| Capture checkpoint hash, repository revision, licence, runtime, VRAM peak, input hash, output checksum | `ProvenanceBody` (contracts 0.5.0) → API cross-checks inputs and raw hash → `jobs.provenance` (migration `0005`) → result endpoint | Done and tested; real values pending GPU |
| Queue-driven jobs with idempotency, timeout, heartbeat, retry, DLQ | Phase 4B machinery, unchanged | Done (4B) |
| Preserve raw geometry | raw OBJ written exactly as returned; adapter does no repair | Done |
| No multi-view claim | `max_views=1`; 2+ images rejected before the runtime is called (tested) | Done |
| Fixed inputs run repeatedly; compare outputs and metadata | `python -m image2mesh_inference.benchmark` (same-seed identical-output check) | Tool done and tested on the mock; **GPU run pending** |
| GPU unavailable, OOM, timeout, worker crash, corrupt output, retry | `GPU_UNAVAILABLE` (retryable), `GPU_OUT_OF_MEMORY` (not auto-retried, user may retry), `RAW_OUTPUT_INVALID` (empty, NaN, bad indices); timeout and crash via 4B leases and `STAGE_TIMEOUT` | Done and tested (fake runtime + integration) |
| A failed geometry stage reuses the raw inference output | `test_failed_geometry_stage_reuses_the_raw_inference_output` | Done |
| MODEL_EVALUATION report (strengths, weaknesses, VRAM, latency, licence) | `docs/MODEL_EVALUATION.md` | Licence part done; measurements empty |

## Files
- Contracts: `engines.py` (pinned revisions, TRELLIS entry `implemented=true`, mesh only), `jobs.py` (provenance fields), version 0.5.0; `job_complete` schema and OpenAPI regenerated.
- Inference worker: `adapters/trellis.py`, `adapters/trellis_runtime.py`, `adapters/base.py` (`AdapterFailure`, `RunInfo`), `jobs.py` (seed, failure mapping, provenance), `registry.py` (lazy TRELLIS factory), `benchmark.py`; `gpu/setup_trellis.sh`, `gpu/README.md`.
- API: `jobs/models.py`, `service.py` (provenance cross-check and storage), `schemas.py`, `router.py`; migration `0005_job_provenance.py` (upgrade, downgrade, upgrade, `alembic check`: no drift).
- Tests: `workers/inference/tests/test_trellis_adapter.py` (new, 20 cases), `test_mock_adapter.py`, `apps/api/tests/test_jobs_integration.py` (+4: provenance stored, 2× tampered provenance, GPU OOM, geometry retry reuses raw), `test_engine_registry_integration.py`.
- Docs: `MODEL_EVALUATION.md` (new), `DECISIONS.md` (D-54), ADR-0011 update, `AI_ENGINE_REGISTRY.md`, `IMPLEMENTATION_PLAN.md`, `REQUIREMENT_TRACEABILITY.md`, `CHANGELOG.md`, `CLAUDE.md`.

## Verification (real output)
`bash scripts/verify.sh`, run after all code changes:
```
366 passed, 213 deselected in 3.55s          (Python unit)
      Tests  28 passed (28)                  (web)
213 passed, 366 deselected in 165.31s        (Python integration)
engine catalogue synced: engines_registered=2 engines_changed=0 engines_retired=0
auth smoke ok: register, email link, login, project create/read, CSRF refusal, signed upload + preflight + download + confirm, mock job to a printable STL, logout
production correctly refuses mock adapter
PASS  Phase 0 documentation gate
PASS  Python format (ruff)
PASS  Python lint (ruff)
PASS  Python types (mypy --strict)
PASS  Contracts and OpenAPI drift
PASS  Python unit tests
PASS  Web lint (eslint)
PASS  Web types (tsc)
PASS  Web unit tests (vitest)
PASS  Repository hygiene
PASS  Start PostgreSQL + Redis (compose)
PASS  Python integration tests
PASS  Web production build
PASS  Smoke: API + workers + web start independently
VERIFY: PASS
```
Before Phase 5: 349 unit, 209 integration, 28 web. Now: 366 unit, 213 integration, 28 web. The baseline run before any change also passed. The docs were finished while this run was going, so the documentation gate was run again afterwards and passed.

**This regression run does not cover TRELLIS itself:** no test loads torch or the real model.

## Added after the report: free-GPU preview (2026-12-11)
- `workers/inference/gpu/trellis_colab.ipynb`: free Colab T4 notebook for manual runs. Setup, photo upload, TRELLIS, print checks, an interactive 3D preview, and a results download.
- `workers/inference/gpu/preview.py`: one image → raw OBJ + print pipeline → `viewer.html`, a page showing the raw and print-ready meshes side by side. It loads three.js 0.187.0 from the jsDelivr CDN, the same version as the web app. Checked with the mock in a browser: both meshes loaded and rendered.
- The web app's job panel viewer was checked in a browser for the first time. With the local stack running and a mock job finished, the GLB loaded and rendered on the grid, and the console showed no errors. This closes that Phase 4B limitation.
- **The notebook has not been run on Colab yet.** Colab's Python version may not match the pinned torch 2.4.0 / xformers / spconv wheels; if setup fails, the error text is what we need.

## What closes the gate
1. Run `workers/inference/gpu/README.md` on a Linux NVIDIA GPU with ≥ 16 GB (free notebook for a manual benchmark, or a paid GPU you approve).
2. Bring back `trellis-bench.json`, `pip-freeze.txt` and the `nvidia-smi` line; fill in `MODEL_EVALUATION.md`; pin the resolved versions.
3. If the licence guard fires (TRELLIS cannot load without a non-commercial package), stop: the engine stays research-only.
4. Read the FlexiCubes fork, DINOv2 and `u2net` licences before any commercial use.
