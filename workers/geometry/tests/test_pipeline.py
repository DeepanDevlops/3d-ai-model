"""Print pipeline: recorded repairs on a copy, the strict gate, export and reopen."""

from __future__ import annotations

import struct
from pathlib import Path

import numpy as np
import pytest
import trimesh
from numpy.typing import NDArray

from image2mesh_contracts import QualityCheck
from image2mesh_geometry.objfile import ObjError, read_obj
from image2mesh_geometry.pipeline import GATE, run
from image2mesh_geometry.stl_check import StlError, read_binary_stl


def _cube() -> tuple[NDArray[np.float64], NDArray[np.int64]]:
    box = trimesh.creation.box(extents=(1, 2, 4))
    return np.asarray(box.vertices, dtype=float), np.asarray(box.faces, dtype=np.int64)


def _failed(checks: tuple[QualityCheck, ...]) -> set[str]:
    return {c.code for c in checks if c.status.value == "fail"}


def test_closed_box_passes_and_is_scaled_to_the_requested_size(tmp_path: Path) -> None:
    v, f = _cube()
    out = run(v, f, 80, tmp_path)
    r = out.report
    assert r.passed and r.gate == GATE and r.units == "mm"
    assert r.bounds_mm == pytest.approx((20, 40, 80))
    assert r.watertight and r.winding_consistent and r.components == 1
    assert out.stl is not None and out.glb is not None
    assert r.stl_bytes == out.stl.stat().st_size == 84 + 50 * 12
    facts = read_binary_stl(out.stl)
    assert facts.bounds_min[2] == pytest.approx(0)  # on the build plate
    assert facts.extent == pytest.approx((20, 40, 80), abs=1e-3)
    assert out.glb.read_bytes()[:4] == b"glTF"
    assert any("Scaled" in s for s in r.repairs)


def test_raw_arrays_are_never_modified(tmp_path: Path) -> None:
    v, f = _cube()
    v0, f0 = v.copy(), f.copy()
    run(v, f, 50, tmp_path)
    assert np.array_equal(v, v0) and np.array_equal(f, f0)


def test_open_mesh_fails_and_writes_no_stl(tmp_path: Path) -> None:
    v, f = _cube()
    out = run(v, f[:-1], 50, tmp_path)
    assert not out.report.passed and out.stl is None and out.glb is None
    assert _failed(out.report.checks) == {"WATERTIGHT"}
    assert out.report.stl_sha256 is None
    assert not (tmp_path / "print.stl").exists()


def test_inverted_winding_is_repaired_and_recorded(tmp_path: Path) -> None:
    v, f = _cube()
    out = run(v, f[:, ::-1].copy(), 50, tmp_path)
    assert out.report.passed
    assert any("Re-oriented" in s for s in out.report.repairs)


def test_duplicate_vertices_and_degenerate_faces_are_repaired(tmp_path: Path) -> None:
    v, f = _cube()
    v2 = np.vstack([v, v[:1]])  # a duplicate of vertex 0
    f2 = np.vstack([f, [[0, 0, 1]], [[len(v), 1, 2]]])  # one zero-area, one via the duplicate
    out = run(v2, f2, 50, tmp_path)
    repairs = " ".join(out.report.repairs)
    assert "Merged 1 duplicate vertices" in repairs
    assert "zero-area" in repairs
    assert out.report.triangle_count >= 12


def test_non_finite_coordinates_fail(tmp_path: Path) -> None:
    v, f = _cube()
    v[0, 0] = np.nan
    out = run(v, f, 50, tmp_path)
    assert not out.report.passed
    assert "FINITE_COORDINATES" in _failed(out.report.checks)


def test_two_shells_are_a_warning_not_a_failure(tmp_path: Path) -> None:
    a = trimesh.creation.box(extents=(1, 1, 1))
    b = trimesh.creation.box(extents=(1, 1, 1))
    b.apply_translation((3, 0, 0))
    v = np.vstack([a.vertices, b.vertices]).astype(float)
    f = np.vstack([a.faces, b.faces + len(a.vertices)]).astype(np.int64)
    out = run(v, f, 50, tmp_path)
    assert out.report.passed and out.report.components == 2
    shell = next(c for c in out.report.checks if c.code == "SINGLE_SHELL")
    assert shell.status.value == "warn"


def test_stl_reader_refuses_truncated_files(tmp_path: Path) -> None:
    path = tmp_path / "bad.stl"
    path.write_bytes(b"\0" * 80 + struct.pack("<I", 2) + b"\0" * 50)
    with pytest.raises(StlError):
        read_binary_stl(path)


def test_stl_reader_counts_zero_area_triangles(tmp_path: Path) -> None:
    path = tmp_path / "flat.stl"
    path.write_bytes(b"\0" * 80 + struct.pack("<I", 1) + struct.pack("<12fH", *([0.0] * 12), 0))
    facts = read_binary_stl(path)
    assert facts.triangles == 1 and facts.zero_area == 1


def test_obj_reader(tmp_path: Path) -> None:
    path = tmp_path / "m.obj"
    path.write_text("# c\nv 0 0 0\nv 1 0 0\nv 1 1 0\nv 0 1 0\nf 1 2 3 4\nf -4 -3 -2\n")
    v, f = read_obj(path)
    assert v.shape == (4, 3) and f.tolist() == [[0, 1, 2], [0, 2, 3], [0, 1, 2]]
    path.write_text("v 0 0 0\nf 1 2 3\n")
    with pytest.raises(ObjError):
        read_obj(path)
    path.write_text("# nothing\n")
    with pytest.raises(ObjError):
        read_obj(path)
