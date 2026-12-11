#!/usr/bin/env bash
# Builds the TRELLIS geometry-only environment on a Linux NVIDIA GPU host (>=16 GB).
# Never run on the developer Mac. See workers/inference/gpu/README.md and D-54.
#
# Deliberately NOT installed (non-commercial licences, docs/MODEL_EVALUATION.md):
#   nvdiffrast, diffoctreerast, mip-splatting diff-gaussian-rasterization.
# Also not installed (not needed for mesh output): kaolin, flash-attn (xformers is used).
# The worker refuses to start if any of the first three is importable.
set -euo pipefail

: "${WORK:=$PWD/trellis-work}"
REPO_URL="https://github.com/microsoft/TRELLIS.git"
REV="193e0502b5cb3eb5997ec457d5340e95d09b158e"   # = TRELLIS_CODE_REVISION in packages/contracts
APP_ROOT="$(cd "$(dirname "$0")/../../.." && pwd)"

command -v nvidia-smi >/dev/null || { echo "no NVIDIA GPU visible"; exit 1; }
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv

mkdir -p "$WORK"
if [ ! -d "$WORK/TRELLIS/.git" ]; then
  git clone "$REPO_URL" "$WORK/TRELLIS"
fi
git -C "$WORK/TRELLIS" fetch --quiet origin "$REV"
git -C "$WORK/TRELLIS" checkout --quiet "$REV"
# FlexiCubes is a submodule (pinned by the TRELLIS commit); cube2mesh imports it.
git -C "$WORK/TRELLIS" submodule update --init --recursive

# Colab's Python often lacks ensurepip, so a plain venv fails there and can leave a
# half-made folder behind. Reuse a venv only if its pip works; otherwise rebuild it, falling
# back to a venv without pip plus pip's official bootstrap script.
PY="$WORK/venv/bin/python"
if ! "$PY" -m pip --version >/dev/null 2>&1; then
  rm -rf "$WORK/venv"
  if ! python3 -m venv "$WORK/venv" >/dev/null 2>&1 || ! "$PY" -m pip --version >/dev/null 2>&1; then
    echo "venv without ensurepip: bootstrapping pip with get-pip.py"
    rm -rf "$WORK/venv"
    python3 -m venv --without-pip "$WORK/venv"
    curl -fsSL https://bootstrap.pypa.io/get-pip.py -o "$WORK/get-pip.py"
    "$PY" "$WORK/get-pip.py"
  fi
fi
"$PY" -m pip --version
PIP=("$PY" -m pip install)
"${PIP[@]}" --upgrade pip
# Versions from TRELLIS setup.sh for its default env (torch 2.4.0 / CUDA 11.8).
"${PIP[@]}" torch==2.4.0 torchvision==0.19.0 --index-url https://download.pytorch.org/whl/cu118
"${PIP[@]}" xformers==0.0.27.post2 --index-url https://download.pytorch.org/whl/cu118
"${PIP[@]}" spconv-cu118
# The subset of TRELLIS "--basic" that the image pipeline imports. Unpinned upstream: the
# resolved versions are recorded by `pip freeze` below and pinned after the spike.
"${PIP[@]}" pillow tqdm easydict scipy ninja rembg onnxruntime trimesh open3d transformers \
  plyfile huggingface_hub safetensors \
  "git+https://github.com/EasternJournalist/utils3d.git@9a4eb15e4021b67b12c460c7057d642626897ec8"
# Image2Mesh packages (contracts, common, inference worker).
"${PIP[@]}" -e "$APP_ROOT/packages/contracts" -e "$APP_ROOT/packages/common" \
  -e "$APP_ROOT/workers/inference" -e "$APP_ROOT/workers/geometry"

"$PY" -m pip freeze > "$WORK/pip-freeze.txt"
"$PY" - <<'PY'
from image2mesh_inference.adapters.trellis_runtime import installed_forbidden
bad = installed_forbidden()
print("non-commercial packages installed:", bad or "none")
raise SystemExit(1 if bad else 0)
PY
echo "SETUP OK"
echo "export TRELLIS_REPO_DIR=$WORK/TRELLIS TRELLIS_WEIGHTS_DIR=$WORK/weights ATTN_BACKEND=xformers SPARSE_ATTN_BACKEND=xformers SPARSE_BACKEND=spconv"
