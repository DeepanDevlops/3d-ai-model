# AI Engine Registry

Status: design plus verified candidate facts. **No engine is integrated.** Nothing here is a benchmark result.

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

Open verification items before integration: TRELLIS submodule and dependency licences (diffoctreerast, modified FlexiCubes, nvdiffrast, kaolin), TRELLIS.2 HF weight licence, the full Hunyuan3D-2/2mv licence, 2mv's accepted view keys (is "right" accepted?), 2mv VRAM, TripoSR output file format and CPU feasibility.

## Onboarding checklist (every model)
1. Official repo and checkpoint located; revision and hash pinned.
2. Code **and** weight licence read; commercial, territory, MAU and output terms recorded.
3. Hardware requirements confirmed on a real run.
4. Input modality confirmed from code, not marketing (multi-view especially).
5. Adapter plus contract tests plus failure tests (OOM, timeout, corrupt output).
6. Benchmark run recorded (BEN-03). Registry entry starts `enabled=false`.
7. Admin enables it, with an audit event.

## Implemented adapters (Phase 1)
| model_id | Kind | Status |
|---|---|---|
| `mock-cube` | **Development/test mock.** No AI: returns the same closed unit cube for any single image. Rejects more than one view (`TOO_MANY_VIEWS`). | Refused at worker startup when `APP_ENV=production`. `AdapterMetadata` itself forbids a mock from claiming commercial approval or a non-`mock-` id. |
