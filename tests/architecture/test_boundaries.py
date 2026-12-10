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


# Control-plane modules (ADR-0003): a module may use another module only through its public
# surface (service functions, request dependencies, role definitions, request schemas), never
# through its tables or routers.
MODULES_DIR = PACKAGES["api"] / "modules"
PUBLIC_SURFACE = {"service", "deps", "roles", "schemas"}


def _first_party_module_imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(), filename=str(path))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            if node.module == "image2mesh_api.modules":
                found.update(f"image2mesh_api.modules.{a.name}" for a in node.names)
            elif node.module.startswith("image2mesh_api.modules."):
                found.add(node.module)
                found.update(f"{node.module}.{a.name}" for a in node.names)
        elif isinstance(node, ast.Import):
            found.update(a.name for a in node.names if a.name.startswith("image2mesh_api.modules."))
    return found


def test_modules_use_each_other_only_through_public_surface() -> None:
    violations = []
    for module_dir in sorted(p for p in MODULES_DIR.iterdir() if p.is_dir()):
        for f in module_dir.rglob("*.py"):
            for name in _first_party_module_imports(f):
                parts = name.split(".")  # image2mesh_api.modules.<module>[.<sub>[.<symbol>]]
                if len(parts) < 4 or parts[2] == module_dir.name:
                    continue
                if parts[3] not in PUBLIC_SURFACE:
                    violations.append(f"{f.relative_to(ROOT)} imports {name}")
    assert not violations, violations


def test_modules_do_not_import_the_app() -> None:
    offenders = [
        str(f.relative_to(ROOT))
        for f in MODULES_DIR.rglob("*.py")
        if "image2mesh_api.main" in _imports_full(f)
    ]
    assert not offenders, offenders


def _imports_full(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(), filename=str(path))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names
