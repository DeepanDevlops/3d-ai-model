"""Development preview: one image -> model -> raw mesh + print pipeline -> 3D viewer page.

    python workers/inference/gpu/preview.py --adapter trellis-image-large \
        --image photo.png --mm 80 --quality high --seeds 1 2 3 --out preview-out

For manual runs on a free GPU notebook (trellis_colab.ipynb) and, with ``--adapter
mock-cube``, on any machine. It is not part of the app: the app runs the same two steps as
separate workers through the job API, always with the checkpoint's default settings.

Quality presets set the TRELLIS sampling steps (both stages): ``standard`` keeps the
checkpoint default, ``high`` uses 25, ``max`` 50. More steps take longer and often give
cleaner shapes; they cannot add detail the model cannot represent. Each seed is a different
attempt from the same photo, so several seeds let you pick the best one.

Writes to --out:
  seed-<n>/raw.obj      the model output exactly as returned (model units, no repair)
  seed-<n>/print.stl    only if the strict print gate passed
  seed-<n>/report.json  quality report + run facts (provenance)
  summary.json          all candidates side by side
  viewer.html           self-contained page to compare them in 3D
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import html
import json
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import trimesh
from numpy.typing import NDArray

from image2mesh_geometry.objfile import read_obj
from image2mesh_geometry.pipeline import run as run_print_pipeline
from image2mesh_inference.adapters.base import (
    AdapterFailure,
    GenerationRequest,
    InputImage,
    ReconstructionAdapter,
    ReportsRunInfo,
)
from image2mesh_inference.adapters.trellis import TrellisImageAdapter
from image2mesh_inference.jobs import write_obj
from image2mesh_inference.registry import build_adapters, trellis_adapter

THREE_VERSION = "0.187.0"  # same pin as apps/web (D-53), loaded from the jsDelivr CDN
MAX_EMBED_BYTES = 60 * 1024 * 1024  # one mesh
MAX_PAGE_BYTES = 150 * 1024 * 1024  # all meshes on the page
QUALITY_STEPS: dict[str, int | None] = {"standard": None, "high": 25, "max": 50}


def _glb_bytes(mesh: trimesh.Trimesh) -> bytes:
    data = mesh.export(file_type="glb")
    if not isinstance(data, bytes):
        raise TypeError("trimesh did not return GLB bytes")
    return data


def raw_preview_glb(vertices: NDArray[np.float64], faces: NDArray[np.int64]) -> bytes:
    """The raw output for viewing only: no repair, no merge, no scaling (process=False)."""
    return _glb_bytes(trimesh.Trimesh(vertices=vertices, faces=faces, process=False))


@dataclass
class Pane:
    title: str
    glb: bytes | None
    empty_text: str


@dataclass
class Candidate:
    seed: int
    ok: bool
    lines: list[str] = field(default_factory=list)
    raw_glb: bytes | None = None
    print_glb: bytes | None = None
    facts: dict[str, Any] = field(default_factory=dict)


def _panes(candidates: list[Candidate]) -> list[Pane]:
    """One seed: raw next to print-ready. Several seeds: one pane each, print-ready when the
    checks passed, otherwise the raw output (labelled), so the page stays a sensible size."""
    if len(candidates) == 1:
        c = candidates[0]
        return [
            Pane(f"Seed {c.seed}: raw model output (unrepaired)", c.raw_glb, "No raw mesh."),
            Pane(
                f"Seed {c.seed}: print-ready mesh (after repairs and checks)",
                c.print_glb,
                "No print-ready mesh: the print checks failed (see the list below).",
            ),
        ]
    panes = []
    for c in candidates:
        if c.print_glb is not None:
            panes.append(Pane(f"Seed {c.seed}: print-ready", c.print_glb, ""))
        else:
            label = "raw output (print checks failed)" if c.ok else "model run failed"
            panes.append(Pane(f"Seed {c.seed}: {label}", c.raw_glb, "Nothing to show."))
    return panes


def viewer_html(panes: list[Pane], lines: list[str]) -> str:
    budget = MAX_PAGE_BYTES
    items = []
    for pane in panes:
        url = ""
        if pane.glb is not None and len(pane.glb) <= min(MAX_EMBED_BYTES, budget):
            budget -= len(pane.glb)
            url = "data:model/gltf-binary;base64," + base64.b64encode(pane.glb).decode("ascii")
        empty = pane.empty_text if pane.glb is None else "Too large to embed; open the files."
        items.append({"title": pane.title, "url": url, "empty": empty})
    data = json.dumps(items).replace("</", "<\\/")
    columns = min(len(panes), 3)
    summary = "".join(f"<li>{html.escape(s)}</li>" for s in lines)
    cdn = f"https://cdn.jsdelivr.net/npm/three@{THREE_VERSION}"
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Image2Mesh preview</title>
<style>
 body{{margin:0;font:14px system-ui,sans-serif;background:#f4f4f5;color:#18181b}}
 .wrap{{display:grid;grid-template-columns:repeat({columns},1fr);gap:8px;padding:8px}}
 .pane{{background:#fff;border:1px solid #d4d4d8;border-radius:6px;overflow:hidden}}
 .pane h2{{font-size:13px;margin:0;padding:6px 10px;border-bottom:1px solid #e4e4e7}}
 .view{{height:400px}} .empty{{padding:20px;color:#71717a}}
 ul{{margin:4px 8px 10px;padding-left:20px}}
</style>
<script type="importmap">{{"imports":{{"three":"{cdn}/build/three.module.js",
"three/addons/":"{cdn}/examples/jsm/"}}}}</script></head>
<body>
<div class="wrap" id="wrap"></div>
<ul>{summary}</ul>
<script type="module">
import * as THREE from "three";
import {{ GLTFLoader }} from "three/addons/loaders/GLTFLoader.js";
import {{ OrbitControls }} from "three/addons/controls/OrbitControls.js";
const panes = {data};
const wrap = document.getElementById("wrap");
panes.forEach((p, i) => {{
  const box = document.createElement("div"); box.className = "pane";
  const h = document.createElement("h2"); h.textContent = p.title; box.appendChild(h);
  const el = document.createElement("div"); el.className = "view"; box.appendChild(el);
  wrap.appendChild(box);
  if (!p.url) {{ const e = document.createElement("div"); e.className = "empty"; e.textContent = p.empty; el.appendChild(e); return; }}
  const renderer = new THREE.WebGLRenderer({{ antialias: true }});
  renderer.setSize(el.clientWidth, el.clientHeight);
  renderer.setPixelRatio(window.devicePixelRatio);
  el.appendChild(renderer.domElement);
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0xfafafa);
  scene.add(new THREE.HemisphereLight(0xffffff, 0x888888, 2.2));
  const sun = new THREE.DirectionalLight(0xffffff, 1.5); sun.position.set(2, 3, 4); scene.add(sun);
  const camera = new THREE.PerspectiveCamera(40, el.clientWidth / el.clientHeight, 0.001, 100000);
  const controls = new OrbitControls(camera, renderer.domElement);
  new GLTFLoader().load(p.url, (gltf) => {{
    const obj = gltf.scene;
    obj.traverse((o) => {{ if (o.isMesh) o.material = new THREE.MeshStandardMaterial({{ color: 0x9aa4b2, roughness: 0.6, side: THREE.DoubleSide }}); }});
    const bounds = new THREE.Box3().setFromObject(obj);
    const size = bounds.getSize(new THREE.Vector3()).length() || 1;
    const centre = bounds.getCenter(new THREE.Vector3());
    camera.position.copy(centre).add(new THREE.Vector3(0.9, 0.7, 1.3).multiplyScalar(size));
    controls.target.copy(centre); controls.update();
    scene.add(obj);
    document.body.dataset["loaded" + i] = "yes";
  }}, undefined, (err) => {{ el.textContent = "Could not load the mesh: " + err; }});
  (function loop() {{ requestAnimationFrame(loop); renderer.render(scene, camera); }})();
}});
</script></body></html>
"""


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _run_seed(
    adapter: ReconstructionAdapter, image: Path, digest: str, seed: int, mm: float, out: Path
) -> Candidate:
    out.mkdir(parents=True, exist_ok=True)
    request = GenerationRequest(
        images=(InputImage(view_role=None, sha256=digest, local_path=str(image)),), seed=seed
    )
    started = time.monotonic()
    try:
        mesh = adapter.normalize_output(adapter.generate(request))
    except AdapterFailure as exc:
        return Candidate(seed, ok=False, lines=[f"Seed {seed}: model run failed: {exc.code}"])
    seconds = time.monotonic() - started
    raw = write_obj(mesh, out / "raw.obj")
    vertices, faces = read_obj(raw)
    with tempfile.TemporaryDirectory() as tmp:
        outcome = run_print_pipeline(vertices, faces, mm, Path(tmp))
        print_glb = outcome.glb.read_bytes() if outcome.glb else None
        if outcome.stl is not None:
            (out / "print.stl").write_bytes(outcome.stl.read_bytes())
    report = outcome.report
    info = adapter.last_run_info() if isinstance(adapter, ReportsRunInfo) else None
    facts: dict[str, Any] = {
        "seed": seed,
        "sampler_steps": info.sampler_steps if info else None,
        "generate_seconds": round(seconds, 2),
        "vram_peak_gb": info.vram_peak_gb if info else None,
        "raw_vertices": len(mesh.vertices),
        "raw_faces": len(mesh.faces),
        "raw_mesh_sha256": _sha256(raw),
        "print_passed": report.passed,
        "failed_checks": [c.code for c in report.checks if c.status.value == "fail"],
        "components": report.components,
    }
    (out / "report.json").write_text(
        json.dumps({"run": facts, "quality": report.model_dump(mode="json")}, indent=2) + "\n"
    )
    peak = f", GPU memory peak {info.vram_peak_gb} GB" if info and info.vram_peak_gb else ""
    verdict = "PASSED" if report.passed else "FAILED (" + ", ".join(facts["failed_checks"]) + ")"
    lines = [
        f"Seed {seed}: {len(mesh.faces):,} triangles, {report.components} part(s), "
        f"{seconds:.1f} s{peak}; print checks {verdict}"
    ]
    return Candidate(seed, True, lines, raw_preview_glb(vertices, faces), print_glb, facts)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="image2mesh-preview")
    parser.add_argument("--adapter", default="trellis-image-large")
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--mm", type=float, default=80.0, help="longest side of the print")
    parser.add_argument("--quality", choices=sorted(QUALITY_STEPS), default="standard")
    parser.add_argument("--seeds", type=int, nargs="+", default=[1234])
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    steps = QUALITY_STEPS[args.quality]

    t0 = time.monotonic()
    adapter: ReconstructionAdapter
    if args.adapter == TrellisImageAdapter.MODEL_ID:
        adapter = trellis_adapter(steps)
    else:  # mock and other adapters have no step setting
        adapter = build_adapters("development", [args.adapter])[args.adapter]
        steps = None
    load_s = time.monotonic() - t0
    digest = _sha256(args.image)
    candidates = [
        _run_seed(adapter, args.image, digest, seed, args.mm, args.out / f"seed-{seed}")
        for seed in args.seeds
    ]
    meta = adapter.metadata()
    info = adapter.last_run_info() if isinstance(adapter, ReportsRunInfo) else None
    summary = {
        "model_id": meta.model_id,
        "model_version": meta.version,
        "is_mock": meta.is_mock,
        "commercial_eligibility": meta.commercial_eligibility.value,
        "code_revision": info.code_revision if info else None,
        "checkpoint_sha256": info.checkpoint_sha256 if info else None,
        "quality": args.quality,
        "sampler_steps": steps,
        "load_seconds": round(load_s, 2),
        "input_sha256": digest,
        "candidates": [c.facts or {"seed": c.seed, "failed": True} for c in candidates],
    }
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    lines = [
        f"Model: {meta.model_id} ({'MOCK, not AI' if meta.is_mock else 'real model'}); "
        f"commercial use: {meta.commercial_eligibility.value}",
        f"Quality: {args.quality} (sampling steps: {steps or 'model default / not used'}); "
        f"model loaded in {load_s:.1f} s",
        *(line for c in candidates for line in c.lines),
        "Each seed is a different attempt from the same photo. The hidden sides are invented "
        "by the model; this is not a measurement of the object.",
    ]
    (args.out / "viewer.html").write_text(viewer_html(_panes(candidates), lines))
    print("\n".join(lines))
    print(f"wrote {args.out}/viewer.html")
    return 0 if any(c.ok for c in candidates) else 1


if __name__ == "__main__":
    sys.exit(main())
