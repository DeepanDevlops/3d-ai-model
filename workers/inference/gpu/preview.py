"""Development preview: one image -> model -> raw mesh + print pipeline -> 3D viewer page.

    python workers/inference/gpu/preview.py --adapter trellis-image-large \
        --image photo.png --mm 80 --out preview-out

For manual runs on a free GPU notebook (trellis_colab.ipynb) and, with ``--adapter
mock-cube``, on any machine. It is not part of the app: the app runs the same two steps as
separate workers through the job API.

Writes to --out:
  raw.obj            the model output exactly as returned (model units, no repair)
  print.stl          only if the strict print gate passed
  report.json        quality report + run facts (provenance)
  viewer.html        self-contained page: raw output and print-ready mesh side by side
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
    ReportsRunInfo,
)
from image2mesh_inference.jobs import write_obj
from image2mesh_inference.registry import build_adapters

THREE_VERSION = "0.187.0"  # same pin as apps/web (D-53), loaded from the jsDelivr CDN
MAX_EMBED_BYTES = 60 * 1024 * 1024


def _glb_bytes(mesh: trimesh.Trimesh) -> bytes:
    data = mesh.export(file_type="glb")
    if not isinstance(data, bytes):
        raise TypeError("trimesh did not return GLB bytes")
    return data


def raw_preview_glb(vertices: NDArray[np.float64], faces: NDArray[np.int64]) -> bytes:
    """The raw output for viewing only: no repair, no merge, no scaling (process=False)."""
    return _glb_bytes(trimesh.Trimesh(vertices=vertices, faces=faces, process=False))


def viewer_html(raw_glb: bytes, print_glb: bytes | None, summary: list[str]) -> str:
    def data_url(blob: bytes | None) -> str:
        if blob is None or len(blob) > MAX_EMBED_BYTES:
            return ""
        return "data:model/gltf-binary;base64," + base64.b64encode(blob).decode("ascii")

    lines = "".join(f"<li>{html.escape(s)}</li>" for s in summary)
    cdn = f"https://cdn.jsdelivr.net/npm/three@{THREE_VERSION}"
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Image2Mesh preview</title>
<style>
 body{{margin:0;font:14px system-ui,sans-serif;background:#f4f4f5;color:#18181b}}
 .wrap{{display:grid;grid-template-columns:1fr 1fr;gap:8px;padding:8px}}
 .pane{{background:#fff;border:1px solid #d4d4d8;border-radius:6px;overflow:hidden}}
 .pane h2{{font-size:13px;margin:0;padding:6px 10px;border-bottom:1px solid #e4e4e7}}
 .view{{height:420px}} .empty{{padding:20px;color:#71717a}}
 ul{{margin:4px 8px 10px;padding-left:20px}}
</style>
<script type="importmap">{{"imports":{{"three":"{cdn}/build/three.module.js",
"three/addons/":"{cdn}/examples/jsm/"}}}}</script></head>
<body>
<div class="wrap">
 <div class="pane"><h2>Raw model output (unrepaired, model units)</h2><div class="view" id="raw"></div></div>
 <div class="pane"><h2>Print-ready mesh (after repairs and print checks)</h2><div class="view" id="print"></div></div>
</div>
<ul>{lines}</ul>
<script type="module">
import * as THREE from "three";
import {{ GLTFLoader }} from "three/addons/loaders/GLTFLoader.js";
import {{ OrbitControls }} from "three/addons/controls/OrbitControls.js";
function show(id, url, emptyText) {{
  const el = document.getElementById(id);
  if (!url) {{ el.innerHTML = '<div class="empty"></div>'; el.firstChild.textContent = emptyText; return; }}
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
  new GLTFLoader().load(url, (gltf) => {{
    const obj = gltf.scene;
    obj.traverse((o) => {{ if (o.isMesh) o.material = new THREE.MeshStandardMaterial({{ color: 0x9aa4b2, roughness: 0.6, side: THREE.DoubleSide }}); }});
    const box = new THREE.Box3().setFromObject(obj);
    const size = box.getSize(new THREE.Vector3()).length() || 1;
    const centre = box.getCenter(new THREE.Vector3());
    camera.position.copy(centre).add(new THREE.Vector3(0.9, 0.7, 1.3).multiplyScalar(size));
    controls.target.copy(centre); controls.update();
    scene.add(obj);
    document.body.dataset[id] = "loaded";
  }}, undefined, (err) => {{ el.textContent = "Could not load the mesh: " + err; }});
  (function loop() {{ requestAnimationFrame(loop); renderer.render(scene, camera); }})();
}}
show("raw", "{data_url(raw_glb)}", "Raw mesh too large to embed; download raw.obj.");
show("print", "{data_url(print_glb)}", "No print-ready mesh: the print checks failed (see the list below).");
</script></body></html>
"""


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="image2mesh-preview")
    parser.add_argument("--adapter", default="trellis-image-large")
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--mm", type=float, default=80.0, help="longest side of the print")
    parser.add_argument("--seed", type=int, default=1234)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)

    t0 = time.monotonic()
    adapter = build_adapters("development", [args.adapter])[args.adapter]
    load_s = time.monotonic() - t0
    digest = _sha256(args.image)
    request = GenerationRequest(
        images=(InputImage(view_role=None, sha256=digest, local_path=str(args.image)),),
        seed=args.seed,
    )
    t1 = time.monotonic()
    try:
        mesh = adapter.normalize_output(adapter.generate(request))
    except AdapterFailure as exc:
        print(f"model run failed: {exc.code}: {exc.message}")
        return 1
    gen_s = time.monotonic() - t1
    raw = write_obj(mesh, args.out / "raw.obj")
    vertices, faces = read_obj(raw)
    raw_glb = raw_preview_glb(vertices, faces)

    with tempfile.TemporaryDirectory() as tmp:
        outcome = run_print_pipeline(vertices, faces, args.mm, Path(tmp))
        print_glb = outcome.glb.read_bytes() if outcome.glb else None
        if outcome.stl is not None:
            (args.out / "print.stl").write_bytes(outcome.stl.read_bytes())
    report = outcome.report
    meta = adapter.metadata()
    info = adapter.last_run_info() if isinstance(adapter, ReportsRunInfo) else None
    facts: dict[str, Any] = {
        "model_id": meta.model_id,
        "model_version": meta.version,
        "is_mock": meta.is_mock,
        "license_id": meta.license_id,
        "commercial_eligibility": meta.commercial_eligibility.value,
        "code_revision": info.code_revision if info else None,
        "checkpoint_sha256": info.checkpoint_sha256 if info else None,
        "vram_peak_gb": info.vram_peak_gb if info else None,
        "seed": args.seed,
        "load_seconds": round(load_s, 2),
        "generate_seconds": round(gen_s, 2),
        "input_sha256": digest,
        "raw_mesh_sha256": _sha256(raw),
        "raw_vertices": len(mesh.vertices),
        "raw_faces": len(mesh.faces),
    }
    (args.out / "report.json").write_text(
        json.dumps({"run": facts, "quality": report.model_dump(mode="json")}, indent=2) + "\n"
    )
    failed = [f"{c.code}: {c.message}" for c in report.checks if c.status.value == "fail"]
    summary = [
        f"Model: {meta.model_id} ({'MOCK, not AI' if meta.is_mock else 'real model'}); "
        f"commercial use: {meta.commercial_eligibility.value}",
        f"Raw output: {len(mesh.vertices):,} vertices, {len(mesh.faces):,} triangles; "
        f"generated in {gen_s:.1f} s"
        + (f", GPU memory peak {info.vram_peak_gb} GB" if info and info.vram_peak_gb else ""),
        f"Print checks ({report.gate}): {'PASSED' if report.passed else 'FAILED'}; "
        f"size {' x '.join(f'{v:.1f}' for v in report.bounds_mm)} mm",
        *(f"Failed check: {f}" for f in failed),
        *(f"Repair: {r}" for r in report.repairs),
        "The hidden sides are invented by the model; this is not a measurement of the object.",
    ]
    (args.out / "viewer.html").write_text(viewer_html(raw_glb, print_glb, summary))
    print("\n".join(summary))
    print(f"wrote {args.out}/viewer.html")
    return 0


if __name__ == "__main__":
    sys.exit(main())
