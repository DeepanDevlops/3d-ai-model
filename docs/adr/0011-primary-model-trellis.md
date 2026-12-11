# ADR-0011: Primary reconstruction model — Microsoft TRELLIS
- Status: **Accepted** by user on 2026-12-10

## Context
Phase 5 must integrate exactly one licensed model. Candidates were TripoSR, TRELLIS, TRELLIS.2 and Hunyuan3D-2.1/2mv (AI_ENGINE_REGISTRY.md). The user chose Microsoft TRELLIS.

## Decision
The first real adapter (Phase 5) is **TRELLIS**, checkpoint `microsoft/TRELLIS-image-large` (1.2B), single-image mode. The exact repo revision and checkpoint hash are pinned at integration time.

## Verified facts (official sources, 2026-12-10)
- Code: MIT ("TRELLIS models and the majority of the code are licensed under the MIT License").
- Weights: the Hugging Face model card carries the tag "License: mit". No separate licence file was checked in the HF file tree.
- Hardware: "An NVIDIA GPU with at least 16GB of memory is necessary", verified on A100/A6000. "Tested only on Linux".
- Toolchain: Python ≥3.8, CUDA 11.8 or 12.2, PyTorch 2.4.0 default env, flash-attn by default with an xformers fallback (`ATTN_BACKEND=xformers`) for GPUs without flash-attn.
- Outputs: 3D Gaussians, radiance field and mesh. GLB via `postprocessing_utils.to_glb`.
- Multi-image: "tuning-free algorithm without training a specialized model, so it may not give the best results".

## Consequences
1. **No local inference.** The M1 Mac cannot run it. Dev and CI keep using `mock-*` adapters (ADR-0010).
2. **Phase 5 entry gate:** one reproducible run on a remote Linux NVIDIA GPU with ≥16 GB, with user approval. Whether a free tier provides a suitable GPU, and whether flash-attn or xformers works on it, must be confirmed during that spike, not assumed.
3. **Multi-view:** TRELLIS multi-image is registered as `capability_status=experimental`. It does not by itself satisfy the Phase 6 gate ("true multi-view behaviour demonstrated"). See ADR-0009.
4. **Licence follow-up before commercial launch:** README states that submodules (diffoctreerast, a modified FlexiCubes) have their own licences, and setup can pull other rasterization dependencies (e.g. nvdiffrast, kaolin). Each must be read before commercial use. Status: `commercial_eligibility=pending_legal` until done.
5. Hunyuan3D models are deferred, which removes the EU/UK/South Korea territory risk (D-17) from the critical path.
6. TripoSR stays a possible low-VRAM fallback. It is not integrated unless approved later.

## Alternatives
- TripoSR: lower VRAM (~6 GB) and MIT, but the PRD does not expect detailed figurine quality.
- TRELLIS.2: needs ≥24 GB. Can be considered later as a premium route.
- Hunyuan3D: blocked by the territory decision.

## Update 2026-12-11 (Phase 5, D-54)
The licence review of consequence 4 is done: nvdiffrast, diffoctreerast and diff-gaussian-rasterization are non-commercial. TRELLIS is therefore integrated **geometry-only**, without them. Details and the remaining open items are in `docs/MODEL_EVALUATION.md`.
