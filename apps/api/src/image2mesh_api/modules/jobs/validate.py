"""Cheap structural checks on worker uploads: headers and sizes only, never a mesh parse.

Workers are trusted less than the API: a confused or compromised worker must not be able to
store something that is not what its name says. Real geometry checks run in the geometry
worker (print gate) and the reopen test; this only refuses the wrong file type.
"""

from __future__ import annotations

import struct
from pathlib import Path

STL_HEADER = 80
STL_TRIANGLE = 50


def _stl(size: int, head: bytes) -> str | None:
    if size < STL_HEADER + 4 + STL_TRIANGLE:
        return "The STL is too small to hold a triangle."
    (count,) = struct.unpack_from("<I", head, STL_HEADER)
    if count < 1 or size != STL_HEADER + 4 + count * STL_TRIANGLE:
        return "The file is not a binary STL (size does not match the triangle count)."
    return None


def _glb(size: int, head: bytes) -> str | None:
    if size < 12 or head[:4] != b"glTF":
        return "The preview is not a GLB file."
    version, length = struct.unpack_from("<II", head, 4)
    if version != 2 or length != size:
        return "The preview is not a glTF 2.0 binary of the declared length."
    return None


def _obj(size: int, head: bytes) -> str | None:
    try:
        text = head.decode("ascii")
    except UnicodeDecodeError:
        return "The raw mesh is not a text OBJ file."
    if size == 0 or not any(line.startswith("v ") for line in text.splitlines()):
        return "The raw mesh has no vertices."
    return None


_CHECKS = {"print_stl": _stl, "preview_glb": _glb, "raw_mesh": _obj}


def check_artifact(name: str, path: Path) -> str | None:
    check = _CHECKS.get(name)
    if check is None:
        return "Unknown artifact."
    with path.open("rb") as fh:
        head = fh.read(4096)
    return check(path.stat().st_size, head)
