import pytest

from image2mesh_inference.adapters.base import GenerationRequest, InputImage, RawMesh
from image2mesh_inference.adapters.mock_cube import MockCubeAdapter
from image2mesh_inference.registry import (
    MockAdapterInProductionError,
    UnknownAdapterError,
    build_adapters,
)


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
        build_adapters("development", ["trellis-image-large"])
