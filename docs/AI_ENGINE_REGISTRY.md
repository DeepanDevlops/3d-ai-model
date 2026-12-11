# AI Engine Registry

Status: registry, router and admin API implemented (Phase 4). **No real engine is integrated** (only the development mock). Nothing here is a benchmark result.

## Adapter contract (ADR-0005)
```
validate_capabilities(request) -> Ok | Rejection(reason_code)
estimate_resources(request)   -> {min_vram_gb, est_runtime_range?, cpu_ok}
generate(input_bundle, settings, ctx) -> RawResult   # ctx: cancellation, heartbeat, temp dir
normalize_output(raw)          -> RawMeshArtifact(s) + provenance
report_metadata()              -> {model_id, version, checkpoint_hash, repo_revision, license_id, ...}
```
Rules: an adapter must reject inputs it cannot genuinely use, such as several views on a single-view checkpoint. Mock adapters have `model_id` prefixed `mock-`, set `is_mock=true`, and production config rejects them at startup.

## Registry fields
model_id, version, adapter, supported_input_modes, max_views, accepted_view_roles, supported_categories, supported_purposes, texture_support, geometry_characteristics, min_vram_gb, est_runtime, output_types, checkpoint {repo, revision, hash}, license_id, commercial_eligibility ∈ {approved, pending_legal, blocked}, territory_restrictions, capability_status ∈ {verified, experimental, unsupported}, known_limitations, enabled, health, benchmark_version.

## Candidate facts — verified 2026-12-10 from official READMEs/model cards
These are claims as stated by the vendors, not our measurements.

| Candidate | Inputs (as stated) | Stated hardware | Licence (as stated) | Our classification |
|---|---|---|---|---|
| **TripoSR** (VAST-AI-Research/TripoSR) | Single image ("from a Single Image"); CLI accepts several paths as separate jobs | ~6 GB VRAM default; CUDA "if available"; CPU not stated | MIT, stated to cover code **and** pretrained models | Single-view baseline. Low-resource candidate for the first real adapter (Phase 5). |
| **TRELLIS** (microsoft/TRELLIS), ckpt `microsoft/TRELLIS-image-large` (1.2B) | Single image; text (separate models); multi-image via **"tuning-free algorithm"** that "may not give the best results" | NVIDIA ≥16 GB; tested only on Linux; CUDA 11.8/12.2; flash-attn default | Code and models MIT per README; HF weights tagged "License: mit" (checked 2026-12-10); submodule licences not yet read | **Chosen primary model (ADR-0011)** for Phase 5, single-view. Multi-image: **experimental**, never "verified multi-view". |
| **TRELLIS.2** (microsoft/TRELLIS.2), ckpt `microsoft/TRELLIS.2-4B` | Image-to-3D; multi-image **not stated** | NVIDIA ≥24 GB; Linux only; CUDA 12.4 | MIT per README; HF weight licence **not yet read** | Single-view premium candidate. Separate family, benchmarked on its own. |
| **Hunyuan3D-2.1** (Tencent-Hunyuan/Hunyuan3D-2.1) | Single image; shape plus PBR paint | 10 GB shape, 21 GB texture, 29 GB both | Tencent Hunyuan 3D 2.1 Community Licence: **excludes EU, UK, South Korea**; separate licence above **1M MAU**; outputs may not be used to improve other AI models; Hong Kong law | `commercial_eligibility=pending_legal` |
| **Hunyuan3D-2mv**, ckpt `tencent/Hunyuan3D-2mv` (`hunyuan3d-dit-v2-mv`, 1.1B; fast/turbo variants) | Dict of named views. Model card example uses front/left/back. Card: "finetuned … to support multiview controlled shape generation". Shape only. | VRAM **not stated** | HF tag "tencent-hunyuan-community". Full licence text **not yet read**. | Strongest **genuine multi-view** candidate for Phase 6, pending licence and territory decision. |
| **Hunyuan3D-2mini** (`hunyuan3d-dit-v2-mini`, 0.6B) | Single image, shape | Not stated | Community licence family (unverified) | Possible low-VRAM alternative. Needs verification. |

TRELLIS dependency licences were read in Phase 5 (`MODEL_EVALUATION.md`, D-54): nvdiffrast, diffoctreerast and diff-gaussian-rasterization are non-commercial and not used; the FlexiCubes fork, DINOv2 and `u2net` are still open. Other open items: TRELLIS.2 HF weight licence, the full Hunyuan3D-2/2mv licence, 2mv's accepted view keys (is "right" accepted?), 2mv VRAM, TripoSR output file format and CPU feasibility.

## Implemented registry (Phase 4)
- **Catalogue** (`packages/contracts/src/image2mesh_contracts/engines.py`, `ENGINE_CATALOG`): the code-owned facts of each engine. Inference-worker adapters return exactly this metadata (test `test_worker_adapters_match_the_shared_engine_catalogue`).
- **Table** `engines` (DATABASE.md). `bash scripts/dev.sh migrate` runs `python -m image2mesh_api.maintenance sync-engines`, which inserts new engines **disabled**, disables an engine whose code-owned facts changed, clears the benchmark on a new version, and retires engines no longer in the catalogue (and mocks in production). Every sync change is audited (`engine.registered`, `engine.catalog_changed`, `engine.retired`).
- **Admin API** `/api/v1/admin/engines` (platform admins, D-43): list, read, edit admin-owned fields with optimistic locking. Audited as `engine.enabled`, `engine.disabled` or `engine.updated` with old and new values.
- **Enable rules** (service and DB CHECK): in catalogue, implemented, `capability_status=verified`; real engines also `commercial_eligibility=approved` and a `benchmark_version`; mocks never in production.

Registered now:
| model_id | Implemented | Capability | Licence status | Enabled by default |
|---|---|---|---|---|
| `mock-cube` | yes (development/test only) | verified (it really returns a cube) | not_applicable | no |
| `trellis-image-large` | **yes** (Phase 5, geometry only, not yet GPU-run) | experimental | pending_legal | no, and cannot be enabled until implemented, verified, approved and benchmarked |

## Routing rules (Phase 4, D-46)
The router (`apps/api/src/image2mesh_api/modules/routing/policy.py`) is a pure function, tested by `apps/api/tests/test_routing_policy.py` (table-driven plus a 3,000-state randomised invariant sweep).
1. **User intent first.** A `planned` purpose or structure, or a structure the purpose does not offer → `UNSUPPORTED` (`PURPOSE_NOT_AVAILABLE`, `STRUCTURE_NOT_AVAILABLE`, `STRUCTURE_INCOMPATIBLE`).
2. **Inputs.** No image, a blocking finding or unconfirmed inputs → `NEED_MORE_INPUT` (`NO_INPUT`, `INPUT_BLOCKING`, `INPUTS_NOT_CONFIRMED`).
3. **Engine rules** (all failures reported): `NOT_IN_CATALOG`, `NOT_IMPLEMENTED`, `DISABLED`, `MOCK_IN_PRODUCTION`, `LICENSE_NOT_APPROVED`, `CAPABILITY_NOT_VERIFIED`, `PURPOSE_NOT_SUPPORTED`, `STRUCTURE_NOT_SUPPORTED`, `OUTPUT_TYPE_MISSING`, `NEEDS_MORE_VIEWS`, `SINGLE_VIEW_ONLY`, `TOO_MANY_VIEWS`, `VIEW_ROLES_NOT_ACCEPTED`, `CATEGORY_UNKNOWN` / `CATEGORY_NOT_SUPPORTED`, `INPUT_RESOLUTION_TOO_LOW`. The first six are operator state and are hidden from non-admins in the preview.
4. **No eligible engine:** if some engine fails only on input it could be given (more views, accepted roles, higher resolution) → `NEED_MORE_INPUT`; a multi-view request with only single-view engines → `UNSUPPORTED` `MULTI_VIEW_NOT_AVAILABLE` (never downgraded silently); otherwise `UNSUPPORTED` `NO_ELIGIBLE_ENGINE`.
5. **Capacity:** an eligible engine needs a live worker serving it with enough declared VRAM (D-48). None → `UNAVAILABLE` `NO_WORKER_CAPACITY`; Redis unreadable → `UNAVAILABLE` `WORKER_STATUS_UNAVAILABLE`.
6. **Ranking:** measured benchmark score for the purpose (scores without a benchmark version are ignored; unmeasured engines last), then queue age, then measured runtime, then model id. A user's preferred engine moves to the front only if eligible.
7. **Result:** primary and fallback (next in the same list, so it meets the same requirements), reasons and warnings (`NO_BENCHMARK`, `NO_FALLBACK`, `MOCK_ENGINE`, `PROFILE_EXPERIMENTAL`, `CATEGORY_UNKNOWN`, `INPUT_WARNINGS_ACKNOWLEDGED`, `PREFERRED_ENGINE_NOT_ELIGIBLE`).

## Onboarding checklist (every model)
1. Official repo and checkpoint located; revision and hash pinned.
2. Code **and** weight licence read; commercial, territory, MAU and output terms recorded.
3. Hardware requirements confirmed on a real run.
4. Input modality confirmed from code, not marketing (multi-view especially).
5. Adapter plus contract tests plus failure tests (OOM, timeout, corrupt output).
6. Add or update the `ENGINE_CATALOG` entry (code-owned facts only; reviewed in the PR) and register the adapter factory in the inference worker. The catalogue/worker consistency test must pass. Run `maintenance sync-engines`: the row starts `enabled=false`.
7. Benchmark run recorded (BEN-03). An admin records `benchmark_version` and per-purpose scores, measured runtime and minimum input resolution through the admin API.
8. Legal review complete → admin sets `commercial_eligibility=approved`; capability confirmed → `capability_status=verified`.
9. Admin enables it (audited). The API and the database both refuse this until steps 6–8 are recorded.
10. Deploy workers with `ENABLED_ADAPTERS` including the engine and `WORKER_GPU_VRAM_GB` at or above its minimum. Check `POST /projects/{id}/routing/preview` as an admin to see every exclusion reason.

## Implemented adapters (Phase 1)
| model_id | Kind | Status |
|---|---|---|
| `mock-cube` | **Development/test mock.** No AI: returns the same closed unit cube for any single image. Rejects more than one view (`TOO_MANY_VIEWS`). | Refused at worker startup when `APP_ENV=production`. `AdapterMetadata` itself forbids a mock from claiming commercial approval or a non-`mock-` id. |
