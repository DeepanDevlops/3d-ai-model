import numpy as np
import trimesh

from image2mesh_geometry.inspection import inspect_mesh, mesh_from_arrays
from image2mesh_geometry.main import self_test


def test_closed_box_is_watertight() -> None:
    r = inspect_mesh(trimesh.creation.box(extents=(10, 20, 30)))
    assert r.is_watertight and r.is_winding_consistent
    assert r.triangle_count == 12 and r.components == 1
    assert r.bounds_extent == (10.0, 20.0, 30.0)
    assert r.finite_bounds and r.degenerate_faces == 0


def test_open_box_is_not_watertight_and_not_repaired() -> None:
    box = trimesh.creation.box()
    open_box = mesh_from_arrays(
        tuple(map(tuple, box.vertices)),
        tuple(map(tuple, box.faces[:-1])),  # drop one triangle
    )
    r = inspect_mesh(open_box)
    assert not r.is_watertight
    assert r.triangle_count == 11  # inspection did not silently fill the hole


def test_two_separate_boxes_are_two_components() -> None:
    a = trimesh.creation.box()
    b = trimesh.creation.box()
    b.apply_translation((5, 0, 0))
    merged = trimesh.util.concatenate([a, b])
    assert isinstance(merged, trimesh.Trimesh)
    r = inspect_mesh(merged)
    assert r.components == 2


def test_degenerate_face_counted() -> None:
    v = ((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (2.0, 0.0, 0.0), (0.0, 1.0, 0.0))
    f = ((0, 1, 2), (0, 1, 3))  # first triangle is collinear: zero area
    assert inspect_mesh(mesh_from_arrays(v, f)).degenerate_faces == 1


def test_non_finite_bounds_detected() -> None:
    v = ((0.0, 0.0, 0.0), (np.inf, 0.0, 0.0), (0.0, 1.0, 0.0))
    assert not inspect_mesh(mesh_from_arrays(v, ((0, 1, 2),))).finite_bounds


def test_self_test_passes_on_this_machine() -> None:
    self_test()
