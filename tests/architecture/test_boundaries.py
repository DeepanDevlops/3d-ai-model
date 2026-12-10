"""Module boundary rules (ADR-0003, SEC-04), checked by parsing imports.

- contracts imports nothing first-party and no I/O libraries.
- common may import contracts only.
- workers never import the API, never each other, and never a database driver.
- the API never imports worker code.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

PACKAGES = {
    "contracts": ROOT / "packages/contracts/src/image2mesh_contracts",
    "common": ROOT / "packages/common/src/image2mesh_common",
    "api": ROOT / "apps/api/src/image2mesh_api",
    "inference": ROOT / "workers/inference/src/image2mesh_inference",
    "geometry": ROOT / "workers/geometry/src/image2mesh_geometry",
}

FORBIDDEN: dict[str, set[str]] = {
    "contracts": {
        "image2mesh_common",
        "image2mesh_api",
        "image2mesh_inference",
        "image2mesh_geometry",
        "redis",
        "psycopg",
        "fastapi",
        "trimesh",
    },
    "common": {
        "image2mesh_api",
        "image2mesh_inference",
        "image2mesh_geometry",
        "psycopg",
        "fastapi",
    },
    "api": {"image2mesh_inference", "image2mesh_geometry", "trimesh"},
    "inference": {"image2mesh_api", "image2mesh_geometry", "psycopg", "sqlalchemy", "fastapi"},
    "geometry": {"image2mesh_api", "image2mesh_inference", "psycopg", "sqlalchemy", "fastapi"},
}


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(), filename=str(path))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.add(node.module.split(".")[0])
    return names


@pytest.mark.parametrize("package", sorted(PACKAGES))
def test_package_respects_boundaries(package: str) -> None:
    files = list(PACKAGES[package].rglob("*.py"))
    assert files, f"no sources found for {package}"
    violations = {
        f"{f.relative_to(ROOT)} imports {name}"
        for f in files
        for name in _imports(f) & FORBIDDEN[package]
    }
    assert not violations, sorted(violations)
