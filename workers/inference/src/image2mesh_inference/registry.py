"""Builds the set of adapters this worker serves, enforcing the mock rule (POL-04)."""

from __future__ import annotations

from collections.abc import Callable

from image2mesh_inference.adapters.base import ReconstructionAdapter
from image2mesh_inference.adapters.mock_cube import MockCubeAdapter

_FACTORIES: dict[str, Callable[[], ReconstructionAdapter]] = {
    MockCubeAdapter.MODEL_ID: MockCubeAdapter,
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
