"""Minimal reader for the raw-mesh OBJ the inference worker writes (``v`` and ``f`` only).

Hostile input is bounded: vertex/face counts are capped and every index is checked.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from numpy.typing import NDArray

MAX_VERTICES = 5_000_000
MAX_FACES = 10_000_000


class ObjError(ValueError):
    pass


def _index(token: str, count: int) -> int:
    raw = int(token.split("/", 1)[0])
    index = raw - 1 if raw > 0 else count + raw  # OBJ is 1-based; negatives are relative
    if not 0 <= index < count:
        msg = "face index out of range"
        raise ObjError(msg)
    return index


def read_obj(path: Path) -> tuple[NDArray[np.float64], NDArray[np.int64]]:
    vertices: list[tuple[float, float, float]] = []
    faces: list[tuple[int, int, int]] = []
    with path.open("r", encoding="ascii") as fh:
        for line in fh:
            parts = line.split()
            if not parts or parts[0].startswith("#"):
                continue
            if parts[0] == "v":
                if len(parts) < 4:
                    raise ObjError("vertex needs three coordinates")
                x, y, z = (float(p) for p in parts[1:4])
                vertices.append((x, y, z))
                if len(vertices) > MAX_VERTICES:
                    raise ObjError("too many vertices")
            elif parts[0] == "f":
                idx = [_index(p, len(vertices)) for p in parts[1:]]
                if len(idx) < 3:
                    raise ObjError("face needs three vertices")
                # Fan-triangulate polygons.
                faces.extend((idx[0], idx[i], idx[i + 1]) for i in range(1, len(idx) - 1))
                if len(faces) > MAX_FACES:
                    raise ObjError("too many faces")
    if not vertices or not faces:
        raise ObjError("the mesh has no vertices or no faces")
    # Non-finite coordinates are kept: the print gate reports them.
    return np.asarray(vertices, dtype=np.float64), np.asarray(faces, dtype=np.int64)
