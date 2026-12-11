"""The real TRELLIS runtime. GPU environment only (workers/inference/gpu/README.md).

Nothing here is imported on a developer machine or in CI: the heavy modules (torch,
huggingface_hub, the TRELLIS source tree) are loaded with ``importlib`` inside
``load_runtime``. It enforces three things before serving a single job:

1. the TRELLIS source checkout is exactly ``TRELLIS_CODE_REVISION``;
2. the checkpoint is downloaded at exactly ``TRELLIS_CHECKPOINT_REVISION`` and hashed;
3. the licence guard (D-54): none of the non-commercial packages is installed, and none is
   loaded after a run.
"""

from __future__ import annotations

import hashlib
import importlib
import importlib.util
import subprocess
import sys
from pathlib import Path
from types import ModuleType

from image2mesh_contracts.engines import (
    TRELLIS_CHECKPOINT_REPO,
    TRELLIS_CHECKPOINT_REVISION,
    TRELLIS_CODE_REVISION,
)
from image2mesh_inference.adapters.trellis import (
    GpuOutOfMemory,
    GpuUnavailable,
    RuntimeMesh,
    RuntimeResult,
)

# Licensed for non-commercial/research use only (docs/MODEL_EVALUATION.md). The adapter's
# mesh-only path must work without them; if it does not, the engine is not commercial.
FORBIDDEN_MODULES = ("nvdiffrast", "diffoctreerast", "diff_gaussian_rasterization")


class RuntimeSetupError(RuntimeError):
    """The GPU environment is not what the adapter was reviewed against. Refuse to start."""


def installed_forbidden() -> list[str]:
    return [m for m in FORBIDDEN_MODULES if importlib.util.find_spec(m) is not None]


def loaded_forbidden(modules: dict[str, object] | None = None) -> list[str]:
    loaded = sys.modules if modules is None else modules
    return sorted({name for name in loaded for m in FORBIDDEN_MODULES if name.split(".")[0] == m})


def checkpoint_digest(root: Path) -> str:
    """SHA-256 over every checkpoint file's relative path and content hash, in sorted order."""
    outer = hashlib.sha256()
    files = sorted(p for p in root.rglob("*") if p.is_file() and not p.name.startswith("."))
    if not files:
        raise RuntimeSetupError("the checkpoint folder is empty")
    for path in files:
        inner = hashlib.sha256()
        with path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                inner.update(chunk)
        outer.update(f"{path.relative_to(root).as_posix()}\0{inner.hexdigest()}\n".encode())
    return outer.hexdigest()


def _git_head(repo: Path) -> str:
    out = subprocess.run(  # noqa: S603 - fixed git command on an operator-configured path
        ["git", "-C", str(repo), "rev-parse", "HEAD"],  # noqa: S607 - git from PATH in the GPU image
        check=True,
        capture_output=True,
        text=True,
    )
    return out.stdout.strip()


class TrellisGpuRuntime:
    code_revision = TRELLIS_CODE_REVISION
    checkpoint_revision = TRELLIS_CHECKPOINT_REVISION

    def __init__(self, torch: ModuleType, pipeline: object, checkpoint_sha256: str) -> None:
        self._torch = torch
        self._pipeline = pipeline
        self.checkpoint_sha256: str | None = checkpoint_sha256

    def run(self, image_path: str, seed: int, steps: int | None = None) -> RuntimeResult:
        torch = self._torch
        image_module = importlib.import_module("PIL.Image")
        if not torch.cuda.is_available():
            raise GpuUnavailable
        torch.cuda.reset_peak_memory_stats()
        # Only the step count is changed; guidance strength stays at the checkpoint default.
        params: dict[str, int] = {"steps": steps} if steps is not None else {}
        try:
            with image_module.open(image_path) as image:
                outputs = self._pipeline.run(  # type: ignore[attr-defined] # TRELLIS pipeline, untyped third-party object
                    image.convert("RGBA"),
                    seed=seed,
                    formats=["mesh"],
                    sparse_structure_sampler_params=params,
                    slat_sampler_params=params,
                )
        except torch.cuda.OutOfMemoryError:
            torch.cuda.empty_cache()
            raise GpuOutOfMemory from None
        bad = loaded_forbidden()
        if bad:
            raise RuntimeSetupError(f"non-commercial modules were loaded during a run: {bad}")
        mesh = outputs["mesh"]
        if isinstance(mesh, list):
            mesh = mesh[0]
        if not getattr(mesh, "success", True):
            return RuntimeResult(RuntimeMesh([], []), _peak(torch))
        vertices = mesh.vertices.detach().double().cpu().numpy().tolist()
        faces = mesh.faces.detach().long().cpu().numpy().tolist()
        return RuntimeResult(
            RuntimeMesh(
                vertices=[(v[0], v[1], v[2]) for v in vertices],
                faces=[(f[0], f[1], f[2]) for f in faces],
            ),
            _peak(torch),
        )


def _peak(torch: ModuleType) -> float:
    return round(float(torch.cuda.max_memory_allocated()) / 1024**3, 3)


def load_runtime(repo_dir: Path, weights_dir: Path) -> TrellisGpuRuntime:
    """Called once at worker start. Every check that fails stops the worker."""
    bad = installed_forbidden()
    if bad:
        raise RuntimeSetupError(
            f"non-commercial packages are installed in this environment: {bad}. "
            "Use workers/inference/gpu/setup_trellis.sh, which leaves them out."
        )
    head = _git_head(repo_dir)
    if head != TRELLIS_CODE_REVISION:
        raise RuntimeSetupError(f"TRELLIS checkout is at {head}, expected {TRELLIS_CODE_REVISION}")
    try:
        torch = importlib.import_module("torch")
        hub = importlib.import_module("huggingface_hub")
    except ImportError as exc:
        raise RuntimeSetupError(f"GPU environment incomplete: {exc}") from exc
    if not torch.cuda.is_available():
        raise RuntimeSetupError("no CUDA GPU is visible to this worker")
    path = Path(
        hub.snapshot_download(
            TRELLIS_CHECKPOINT_REPO,
            revision=TRELLIS_CHECKPOINT_REVISION,
            cache_dir=str(weights_dir),
        )
    )
    digest = checkpoint_digest(path)
    if str(repo_dir) not in sys.path:
        sys.path.insert(0, str(repo_dir))
    pipelines = importlib.import_module("trellis.pipelines")
    pipeline = pipelines.TrellisImageTo3DPipeline.from_pretrained(str(path))
    pipeline.cuda()
    bad = loaded_forbidden()
    if bad:
        raise RuntimeSetupError(f"loading TRELLIS imported non-commercial modules: {bad}")
    return TrellisGpuRuntime(torch, pipeline, digest)
