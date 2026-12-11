"""Fixed-input benchmark for one adapter (PB Phase 5: run fixed inputs repeatedly and compare
outputs and metadata).

    python -m image2mesh_inference.benchmark --adapter trellis-image-large \
        --images bench/chair.png bench/mug.png --repeats 3 --out results.json

Runs in-process, with no API, queue or database. On a developer machine use
``--adapter mock-cube`` to check the script itself. Writes every measured number; nothing
is estimated.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from image2mesh_inference.adapters.base import (
    AdapterFailure,
    GenerationRequest,
    InputImage,
    ReconstructionAdapter,
    ReportsRunInfo,
)
from image2mesh_inference.jobs import write_obj
from image2mesh_inference.registry import build_adapters

BENCH_SEED = 1234


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_one(
    adapter: ReconstructionAdapter, image: Path, seed: int, out_dir: Path
) -> dict[str, Any]:
    digest = _sha256(image)
    request = GenerationRequest(
        images=(InputImage(view_role=None, sha256=digest, local_path=str(image)),), seed=seed
    )
    started = time.monotonic()
    try:
        mesh = adapter.normalize_output(adapter.generate(request))
    except AdapterFailure as exc:
        return {
            "image": image.name,
            "input_sha256": digest,
            "ok": False,
            "code": exc.code,
            "seconds": round(time.monotonic() - started, 3),
        }
    seconds = round(time.monotonic() - started, 3)
    raw = write_obj(mesh, out_dir / f"{image.stem}-{seed}-{int(started * 1000)}.obj")
    info = adapter.last_run_info() if isinstance(adapter, ReportsRunInfo) else None
    return {
        "image": image.name,
        "input_sha256": digest,
        "ok": True,
        "seconds": seconds,
        "vram_peak_gb": info.vram_peak_gb if info else None,
        "vertices": len(mesh.vertices),
        "faces": len(mesh.faces),
        "raw_mesh_sha256": _sha256(raw),
    }


def summarize(runs: list[dict[str, Any]]) -> dict[str, Any]:
    """Per image: did every repeat give the same raw mesh (same seed), and the time range."""
    out: dict[str, Any] = {}
    for name in sorted({r["image"] for r in runs}):
        mine = [r for r in runs if r["image"] == name]
        ok = [r for r in mine if r["ok"]]
        out[name] = {
            "runs": len(mine),
            "succeeded": len(ok),
            "identical_output": len({r["raw_mesh_sha256"] for r in ok}) == 1 if ok else None,
            "seconds_min": min((r["seconds"] for r in ok), default=None),
            "seconds_max": max((r["seconds"] for r in ok), default=None),
            "vram_peak_gb_max": max(
                (r["vram_peak_gb"] for r in ok if r["vram_peak_gb"] is not None), default=None
            ),
        }
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="image2mesh-benchmark")
    parser.add_argument("--adapter", required=True)
    parser.add_argument("--images", nargs="+", type=Path, required=True)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--seed", type=int, default=BENCH_SEED)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--keep-meshes", type=Path, default=None)
    args = parser.parse_args(argv)

    load_started = time.monotonic()
    adapter = build_adapters("development", [args.adapter])[args.adapter]
    load_seconds = round(time.monotonic() - load_started, 3)
    runs: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory() as tmp:
        out_dir = args.keep_meshes or Path(tmp)
        out_dir.mkdir(parents=True, exist_ok=True)
        for _ in range(args.repeats):
            for image in args.images:
                runs.append(run_one(adapter, image, args.seed, out_dir))
    info = adapter.last_run_info() if isinstance(adapter, ReportsRunInfo) else None
    meta = adapter.metadata()
    report = {
        "adapter": meta.model_id,
        "model_version": meta.version,
        "is_mock": meta.is_mock,
        "license_id": meta.license_id,
        "code_revision": info.code_revision if info else None,
        "checkpoint_revision": info.checkpoint_revision if info else None,
        "checkpoint_sha256": info.checkpoint_sha256 if info else None,
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "load_seconds": load_seconds,
        "seed": args.seed,
        "runs": runs,
        "summary": summarize(runs),
    }
    args.out.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report["summary"], indent=2))
    return 0 if all(r["ok"] for r in runs) else 1


if __name__ == "__main__":
    sys.exit(main())
