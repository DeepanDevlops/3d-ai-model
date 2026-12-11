# Model evaluation — TRELLIS-image-large (Phase 5)

Status: **licence reviewed; not yet run on a GPU by this project.** Every "measured" field below stays empty until the GPU spike (`workers/inference/gpu/README.md`) produces real output. Nothing here is estimated.

## Identity (pinned in `packages/contracts/.../engines.py`)
| Item | Value |
|---|---|
| Code | `https://github.com/microsoft/TRELLIS`, commit `193e0502b5cb3eb5997ec457d5340e95d09b158e` (main, 2026-10-27) |
| Checkpoint | `microsoft/TRELLIS-image-large`, HF revision `25e0d31ffbebe4b5a97464dd851910efc3002d96` (2024-12-06): `pipeline.json` and 8 `.safetensors` checkpoints (+ `.json` configs) |
| FlexiCubes | git submodule `MaxtirError/FlexiCubes` at `815e075a2a400d06c48d94c347674344ed6ae5c5` (pinned by the TRELLIS commit) |
| Checkpoint hash | computed at worker start (`checkpoint_digest`: SHA-256 over every file's path and SHA-256) and stored in each job's provenance |
| Mode used | single image → **mesh only** (`formats=["mesh"]`). No GLB/texture export, no Gaussians, no radiance field, no multi-image |

## Licence review (official sources read 2026-12-11)
**Why TRELLIS is MIT but still not cleared for commercial use.** The MIT licence covers Microsoft's own code and the model weights. TRELLIS's standard setup also installs other projects, each with its own licence, and some of them forbid commercial use. Being MIT does not change the licence of the code it calls.

| Component | Licence | Commercial use | On our path? |
|---|---|---|---|
| TRELLIS code | MIT ("TRELLIS models and the majority of the code are licensed under the MIT License") | yes | yes |
| TRELLIS-image-large weights | MIT (HF model card tag) | yes | yes |
| nvdiffrast (NVlabs) | NVIDIA Source Code License: "non-commercially", i.e. research or evaluation only | **no** | **no**: only TRELLIS's GLB texture baking (`postprocessing_utils`) imports it; we never import that module |
| diff-gaussian-rasterization (mip-splatting) | Inria/MPII Gaussian-Splatting licence: research only | **no** | **no**: Gaussian rendering only |
| diffoctreerast | derived from the Inria licence: research only | **no** | **no**: radiance-field rendering only |
| FlexiCubes (TRELLIS uses a fork) | upstream nv-tlabs: Apache-2.0 | yes upstream | **yes** (mesh extraction). The fork's own licence file is **not yet read** |
| kaolin 0.18.0 | Apache-2.0 | yes | **yes**: the FlexiCubes fork imports it (found on the first Colab run, 2026-12-11) |
| DINOv2 (fetched by `torch.hub` at first run) | **not yet read** for the exact weights | ? | yes (image encoder) |
| rembg + `u2net` weights (background removal) | rembg MIT; `u2net` weights **not yet read** | ? | yes (pre-processing) |
| spconv, xformers, torch | Apache-2.0 / BSD | yes | yes |

**Decision (D-54):** integrate the geometry-only path. The setup script does not install the three non-commercial packages, and the worker refuses to start if any of them is importable or gets loaded. **Commercial eligibility stays `pending_legal`** until the FlexiCubes fork, DINOv2 and `u2net` licences are confirmed and a lawyer agrees. The engine cannot be enabled before then (DB constraint + admin API).

The source review found that importing `trellis.pipelines` loads torch, torchvision, PIL, rembg, transformers, open3d, plyfile, utils3d, easydict and FlexiCubes, and none of the three non-commercial packages. It missed that FlexiCubes imports kaolin (Apache-2.0, commercial use allowed); the first Colab run showed it. This was read from the code, not run; the GPU spike proves it (the worker checks `sys.modules` after loading and after every run).

## Hardware (vendor statements, not our measurements)
NVIDIA GPU with ≥ 16 GB, tested by the vendor on A100/A6000, Linux only. We use xformers instead of flash-attn (`ATTN_BACKEND=xformers`) and spconv for sparse convolution.

## Measured (empty until the GPU spike)
| Metric | Value |
|---|---|
| GPU, driver | — |
| Load time (download excluded) | — |
| Seconds per image (min–max over 3 repeats) | — |
| VRAM peak (GB) | — |
| Same seed → identical raw mesh? | — |
| Raw vertices / faces (typical) | — |
| Print gate pass rate on the bench set | — |
| Non-commercial modules loaded | — (must be none) |

## Strengths and weaknesses
Vendor claims only until measured: detailed geometry from one photo, MIT code and weights. Known weaknesses: hidden sides are invented; output is not watertight by guarantee (our print gate decides); multi-image mode is a tuning-free experiment (not used); heavy CUDA stack, Linux only.

## Licence decision
**Research and evaluation only for now.** Not commercial until the open rows above are closed.
