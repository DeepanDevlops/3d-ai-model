from pathlib import Path

import pytest

from image2mesh_contracts import AdapterMetadata, catalog_by_id
from image2mesh_inference.adapters.base import GenerationRequest, InputImage, RawMesh
from image2mesh_inference.adapters.mock_cube import MockCubeAdapter
from image2mesh_inference.adapters.trellis import RuntimeResult, TrellisImageAdapter
from image2mesh_inference.registry import (
    _FACTORIES,
    InsufficientVramError,
    MockAdapterInProductionError,
    UnknownAdapterError,
    build_adapters,
    check_vram,
)


class _NoRuntime:
    code_revision = checkpoint_revision = "none"
    checkpoint_sha256: str | None = None

    def run(self, image_path: str, seed: int, steps: int | None = None) -> RuntimeResult:
        raise AssertionError("not called")


def _img(role: str = "front") -> InputImage:
    return InputImage(view_role=role, sha256="0" * 64, local_path="/dev/null")


def test_mock_metadata_is_clearly_a_mock() -> None:
    meta = MockCubeAdapter().metadata()
    assert meta.is_mock
    assert meta.model_id.startswith("mock-")
    assert "Not AI" in meta.known_limitations[0]


def test_mock_is_deterministic_and_closed() -> None:
    a = MockCubeAdapter()
    req = GenerationRequest(images=(_img(),))
    m1 = a.normalize_output(a.generate(req))
    m2 = a.normalize_output(a.generate(GenerationRequest(images=(_img("back"),), seed=9)))
    assert m1 == m2
    assert len(m1.faces) == 12
    # closed mesh: every undirected edge is shared by exactly two faces
    edges: dict[tuple[int, int], int] = {}
    for f in m1.faces:
        for i in range(3):
            v1, v2 = f[i], f[(i + 1) % 3]
            e = (min(v1, v2), max(v1, v2))
            edges[e] = edges.get(e, 0) + 1
    assert set(edges.values()) == {2}


def test_single_view_adapter_rejects_multiple_views() -> None:
    a = MockCubeAdapter()
    rej = a.validate_capabilities(GenerationRequest(images=(_img("front"), _img("back"))))
    assert rej is not None and rej.code == "TOO_MANY_VIEWS"
    with pytest.raises(ValueError, match="TOO_MANY_VIEWS"):
        a.generate(GenerationRequest(images=(_img("front"), _img("back"))))


def test_rejects_empty_input() -> None:
    rej = MockCubeAdapter().validate_capabilities(GenerationRequest(images=()))
    assert rej is not None and rej.code == "NO_INPUT"


def test_unknown_view_role_rejected() -> None:
    with pytest.raises(ValueError, match="view role"):
        _img("diagonal")


def test_raw_mesh_rejects_bad_indices() -> None:
    with pytest.raises(ValueError, match="out of range"):
        RawMesh(vertices=((0.0, 0.0, 0.0),), faces=((0, 1, 2),))


def test_registry_refuses_mock_in_production() -> None:
    with pytest.raises(MockAdapterInProductionError):
        build_adapters("production", ["mock-cube"])
    assert "mock-cube" in build_adapters("development", ["mock-cube"])


def test_registry_rejects_unknown_adapter() -> None:
    with pytest.raises(UnknownAdapterError):
        build_adapters("development", ["no-such-model"])


def test_worker_adapters_match_the_shared_engine_catalogue() -> None:
    """The control plane routes on ENGINE_CATALOG; every adapter here must declare exactly the
    catalogue's facts, and the catalogue must not claim an adapter exists when it does not."""
    catalog = catalog_by_id()
    for model_id, factory in _FACTORIES.items():
        assert model_id in catalog, model_id
        assert catalog[model_id].implemented
        # TRELLIS needs a GPU runtime to construct; its metadata does not depend on it.
        adapter = (
            TrellisImageAdapter(_NoRuntime())
            if model_id == TrellisImageAdapter.MODEL_ID
            else factory()
        )
        assert adapter.metadata() == catalog[model_id].metadata
    implemented = {mid for mid, spec in catalog.items() if spec.implemented}
    assert implemented == set(_FACTORIES)


def test_worker_refuses_adapter_larger_than_its_gpu() -> None:
    adapters = build_adapters("development", ["mock-cube"])
    check_vram(adapters, None)  # the mock needs no GPU

    class Big(MockCubeAdapter):
        def metadata(self) -> AdapterMetadata:
            return super().metadata().model_copy(update={"min_vram_gb": 16})

    with pytest.raises(InsufficientVramError):
        check_vram({"big": Big()}, 12)
    check_vram({"big": Big()}, 16)


def test_raw_obj_is_the_adapter_output_unchanged(tmp_path: Path) -> None:
    from image2mesh_inference.jobs import write_obj  # noqa: PLC0415 - keeps the import local

    adapter = MockCubeAdapter()
    mesh = adapter.normalize_output(adapter.generate(GenerationRequest(images=(_img(),))))
    lines = write_obj(mesh, tmp_path / "raw.obj").read_text().splitlines()
    vertices = [tuple(float(x) for x in ln.split()[1:]) for ln in lines if ln.startswith("v ")]
    faces = [tuple(int(x) - 1 for x in ln.split()[1:]) for ln in lines if ln.startswith("f ")]
    assert vertices == [tuple(float(c) for c in v) for v in mesh.vertices]
    assert faces == list(mesh.faces)


def test_unlabelled_single_image_is_accepted() -> None:
    image = InputImage(view_role=None, sha256="0" * 64, local_path="/tmp/x.png")  # noqa: S108 - never opened
    assert MockCubeAdapter().validate_capabilities(GenerationRequest(images=(image,))) is None
