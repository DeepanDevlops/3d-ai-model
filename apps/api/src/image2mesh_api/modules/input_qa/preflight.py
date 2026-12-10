"""Run the image sandbox (``image2mesh_imaging.sandbox``) as a constrained subprocess.

The API never decodes untrusted images in its own process (D-36):
- isolated interpreter (``-I``) and an empty environment, so no secrets or DB URLs leak in;
- CPU-time, memory (Linux) and file-size rlimits set by the sandbox itself;
- a wall-clock timeout here, and a process-wide semaphore bounding concurrent decodes.
"""

from __future__ import annotations

import subprocess
import sys
import threading
from dataclasses import dataclass
from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from image2mesh_api.errors import AppError
from image2mesh_contracts import ImageAnalysis, ImageRejection

_RESULT = TypeAdapter(ImageAnalysis | ImageRejection)


@dataclass(frozen=True)
class SandboxConfig:
    max_bytes: int
    max_pixels: int
    min_short_side: int
    timeout_seconds: float
    memory_mb: int


class Preflight:
    def __init__(self, config: SandboxConfig, concurrency: int) -> None:
        self.config = config
        self._slots = threading.BoundedSemaphore(concurrency)

    def run(self, source: Path, out_dir: Path) -> ImageAnalysis | ImageRejection:
        if not self._slots.acquire(timeout=self.config.timeout_seconds):
            raise AppError(503, "IMAGING_BUSY", "Image checks are busy. Try again in a moment.")
        try:
            return self._run(source, out_dir)
        finally:
            self._slots.release()

    def _run(self, source: Path, out_dir: Path) -> ImageAnalysis | ImageRejection:
        c = self.config
        argv = [
            sys.executable,
            "-I",
            "-m",
            "image2mesh_imaging.sandbox",
            "--input",
            str(source),
            "--output-dir",
            str(out_dir),
            "--max-bytes",
            str(c.max_bytes),
            "--max-pixels",
            str(c.max_pixels),
            "--min-short-side",
            str(c.min_short_side),
            "--cpu-seconds",
            str(max(1, int(c.timeout_seconds))),
            "--memory-mb",
            str(c.memory_mb),
        ]
        failed = AppError(
            422,
            "IMAGE_PROCESSING_FAILED",
            "The image could not be processed safely. Re-export it as JPEG or PNG and try again.",
        )
        try:
            proc = subprocess.run(  # noqa: S603 - fixed argv, no shell, empty environment
                argv,
                capture_output=True,
                timeout=c.timeout_seconds,
                env={},
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise failed from exc
        if proc.returncode != 0:
            raise failed
        try:
            return _RESULT.validate_json(proc.stdout)
        except ValidationError as exc:
            raise failed from exc
