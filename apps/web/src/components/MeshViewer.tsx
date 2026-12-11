"use client";

// GLB preview with three.js (ADR-0007, D-53). The preview shows the same derived mesh that
// was exported, in millimetres; it is a look at the geometry, not a quality judgement.

import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";

export function MeshViewer({ url, label }: { url: string; label: string }) {
  const mount = useRef<HTMLDivElement>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const host = mount.current;
    if (!host) return;
    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true });
    } catch {
      // Reported after the effect, like the loader's own error callback below.
      queueMicrotask(() => setError("3D preview needs WebGL, which this browser does not provide."));
      return;
    }
    const width = host.clientWidth || 480;
    const height = 360;
    renderer.setPixelRatio(window.devicePixelRatio);
    renderer.setSize(width, height);
    host.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    scene.background = new THREE.Color(0xf4f4f5);
    scene.add(new THREE.HemisphereLight(0xffffff, 0x888888, 2));
    const sun = new THREE.DirectionalLight(0xffffff, 1.5);
    sun.position.set(1, 2, 3);
    scene.add(sun);
    const camera = new THREE.PerspectiveCamera(40, width / height, 0.1, 100000);
    const controls = new OrbitControls(camera, renderer.domElement);
    let frame = 0;
    let disposed = false;

    new GLTFLoader().load(
      url,
      (gltf) => {
        if (disposed) return;
        const model = gltf.scene;
        // The exported mesh is Z-up (printer convention); three.js is Y-up.
        model.rotation.x = -Math.PI / 2;
        scene.add(model);
        const box = new THREE.Box3().setFromObject(model);
        const size = box.getSize(new THREE.Vector3()).length();
        const centre = box.getCenter(new THREE.Vector3());
        camera.position.copy(centre).add(new THREE.Vector3(size, size * 0.8, size));
        camera.near = size / 100;
        camera.far = size * 100;
        camera.updateProjectionMatrix();
        controls.target.copy(centre);
        scene.add(new THREE.GridHelper(size * 2, 20));
        controls.update();
      },
      undefined,
      () => setError("The preview could not be loaded. The link may have expired; reload the page."),
    );

    const tick = () => {
      controls.update();
      renderer.render(scene, camera);
      frame = requestAnimationFrame(tick);
    };
    tick();

    return () => {
      disposed = true;
      cancelAnimationFrame(frame);
      controls.dispose();
      renderer.dispose();
      host.removeChild(renderer.domElement);
    };
  }, [url]);

  return (
    <figure>
      <div ref={mount} role="img" aria-label={label} style={{ width: "100%", maxWidth: 640 }} />
      <figcaption>
        {error ?? "Drag to rotate, scroll to zoom. Grid squares are a tenth of the model's diagonal."}
      </figcaption>
    </figure>
  );
}
