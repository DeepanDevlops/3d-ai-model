"""Independent binary STL reader for the reopen check (PRD §8.2, ADR-0006).

Written with ``struct`` only and deliberately shares no code with trimesh, which wrote the
file: a bug in the writer cannot hide itself in the check.
"""

from __future__ import annotations

import math
import struct
from dataclasses import dataclass
from pathlib import Path

HEADER = 80
RECORD = struct.Struct("<12fH")  # normal, 3 vertices, attribute byte count


@dataclass(frozen=True)
class StlFacts:
    triangles: int
    size_bytes: int
    bounds_min: tuple[float, float, float]
    bounds_max: tuple[float, float, float]
    all_finite: bool
    zero_area: int

    @property
    def extent(self) -> tuple[float, float, float]:
        lo, hi = self.bounds_min, self.bounds_max
        return (hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2])


class StlError(ValueError):
    pass


def _cross_norm(a: tuple[float, ...], b: tuple[float, ...], c: tuple[float, ...]) -> float:
    u = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
    v = (c[0] - a[0], c[1] - a[1], c[2] - a[2])
    x = u[1] * v[2] - u[2] * v[1]
    y = u[2] * v[0] - u[0] * v[2]
    z = u[0] * v[1] - u[1] * v[0]
    return math.sqrt(x * x + y * y + z * z)


def read_binary_stl(path: Path) -> StlFacts:
    data = path.read_bytes()
    if len(data) < HEADER + 4:
        raise StlError("file too short for a binary STL header")
    (count,) = struct.unpack_from("<I", data, HEADER)
    if count == 0 or len(data) != HEADER + 4 + count * RECORD.size:
        raise StlError("size does not match the triangle count")
    lo = [math.inf] * 3
    hi = [-math.inf] * 3
    finite = True
    zero = 0
    for i in range(count):
        values = RECORD.unpack_from(data, HEADER + 4 + i * RECORD.size)
        corners = (values[3:6], values[6:9], values[9:12])
        if not all(math.isfinite(c) for corner in corners for c in corner):
            finite = False
            continue
        for corner in corners:
            for axis in range(3):
                lo[axis] = min(lo[axis], corner[axis])
                hi[axis] = max(hi[axis], corner[axis])
        if _cross_norm(*corners) <= 1e-12:
            zero += 1
    return StlFacts(
        triangles=count,
        size_bytes=len(data),
        bounds_min=(lo[0], lo[1], lo[2]),
        bounds_max=(hi[0], hi[1], hi[2]),
        all_finite=finite,
        zero_area=zero,
    )
