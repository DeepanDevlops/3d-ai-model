"""Builds the set of adapters this worker serves, enforcing the mock rule (POL-04)."""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path

from image2mesh_inference.adapters.base import ReconstructionAdapter
from image2mesh_inference.adapters.mock_cube import MockCubeAdapter
from image2mesh_inference.adapters.trellis import TrellisImageAdapter


class AdapterSetupError(RuntimeError):
    pass


def trellis_adapter(steps: int | None = None) -> TrellisImageAdapter:
    """GPU environment only. The runtime module is imported here, never at worker import, so
    developer machines and CI never need torch or the TRELLIS checkout. ``steps`` is for
    manual previews; the worker always uses the checkpoint default."""
    repo, weights = os.environ.get("TRELLIS_REPO_DIR"), os.environ.get("TRELLIS_WEIGHTS_DIR")
    if not repo or not weights:
        msg = "trellis-image-large needs TRELLIS_REPO_DIR and TRELLIS_WEIGHTS_DIR (GPU host only)"
        raise AdapterSetupError(msg)
    from image2mesh_inference.adapters.trellis_runtime import load_runtime  # noqa: PLC0415 - GPU-only import, see docstring

    return TrellisImageAdapter(load_runtime(Path(repo), Path(weights)), steps=steps)


_FACTORIES: dict[str, Callable[[], ReconstructionAdapter]] = {
    MockCubeAdapter.MODEL_ID: MockCubeAdapter,
    TrellisImageAdapter.MODEL_ID: trellis_adapter,
}


class MockAdapterInProductionError(RuntimeError):
    pass


class UnknownAdapterError(ValueError):
    pass


def build_adapters(app_env: str, enabled: list[str]) -> dict[str, ReconstructionAdapter]:
    adapters: dict[str, ReconstructionAdapter] = {}
    for model_id in enabled:
        factory = _FACTORIES.get(model_id)
        if factory is None:
            msg = f"no adapter registered for {model_id!r}"
            raise UnknownAdapterError(msg)
        adapter = factory()
        meta = adapter.metadata()
        if meta.is_mock and app_env == "production":
            msg = f"mock adapter {model_id!r} cannot be enabled in production"
            raise MockAdapterInProductionError(msg)
        adapters[model_id] = adapter
    return adapters


class InsufficientVramError(RuntimeError):
    pass


def check_vram(adapters: dict[str, ReconstructionAdapter], gpu_vram_gb: float | None) -> None:
    """Refuse to start serving an adapter the configured GPU cannot hold."""
    available = gpu_vram_gb or 0
    for model_id, adapter in adapters.items():
        needed = adapter.metadata().min_vram_gb
        if needed > available:
            msg = f"{model_id!r} needs {needed} GB of GPU memory; this worker declares {available}"
            raise InsufficientVramError(msg)
