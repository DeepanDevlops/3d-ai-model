# TRELLIS GPU spike (Phase 5 entry gate)

This folder is for a **manually started** run on a Linux NVIDIA GPU with at least 16 GB (ADR-0010, ADR-0011). Nothing here runs on the developer Mac, in CI or in `scripts/verify.sh`.

## What it proves
1. TRELLIS-image-large runs from the pinned code revision and checkpoint revision (`packages/contracts/.../engines.py`).
2. The **geometry-only** path works without the non-commercial packages: nvdiffrast, diffoctreerast and the mip-splatting rasterizer (D-54). If TRELLIS cannot load without them, the spike stops and the engine stays research-only.
3. Real numbers: load time, seconds per image, VRAM peak, vertex and face counts, and whether the same seed gives the same raw mesh.

## Where to run it
- Free notebooks (Colab, Kaggle) only for these **manual benchmark runs**. Their terms do not allow a connected app worker (docs/DEPLOYMENT.md). Free GPUs may have less than 16 GB (a T4 has 16 GB, the minimum); if so, record the failure honestly.
- A paid GPU needs your approval first.

## Steps
```bash
git clone <this repository> app && cd app
bash workers/inference/gpu/setup_trellis.sh          # prints the export line to use next
export TRELLIS_REPO_DIR=... TRELLIS_WEIGHTS_DIR=... ATTN_BACKEND=xformers SPARSE_ATTN_BACKEND=xformers SPARSE_BACKEND=spconv
python -m image2mesh_inference.benchmark --adapter trellis-image-large \
  --images bench/*.png --repeats 3 --out trellis-bench.json
```
Use 3–5 of your own test photos (a single object on a plain background). Do not use customer images.

## What to bring back
- `trellis-bench.json` (no images or meshes in it, only hashes and numbers);
- `trellis-work/pip-freeze.txt` (the resolved versions, to pin);
- the `nvidia-smi` lines the setup script printed;
- the error text if anything failed (OOM, import error, licence guard).

These go into `docs/MODEL_EVALUATION.md`. Do not commit weights, meshes or images.

## Runtime downloads (outside the pinned checkpoint)
TRELLIS fetches more at first run, which the licence review still has to clear:
- DINOv2 image encoder via `torch.hub` (facebookresearch/dinov2);
- rembg's `u2net` background-removal model.
