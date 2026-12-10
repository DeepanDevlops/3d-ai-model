"""Constrained entry point for processing one untrusted image.

    python -I -m image2mesh_imaging.sandbox --input F --output-dir D [limits...]

Prints exactly one JSON document (ImageAnalysis or ImageRejection) on stdout and exits 0.
Any other exit code means the sandbox failed (crash, resource limit, timeout) and the caller
must treat the upload as PROCESSING_FAILED.

The caller starts this with an empty environment (no secrets), in isolated mode (-I), with a
wall-clock timeout. Here we also cap CPU time, address space (Linux; macOS ignores it) and
the size of files written.
"""

from __future__ import annotations

import argparse
import resource
import sys
from pathlib import Path

from image2mesh_imaging.analyze import Limits, process


def _limit(kind: int, value: int) -> None:
    try:
        _soft, hard = resource.getrlimit(kind)
        cap = value if hard == resource.RLIM_INFINITY else min(value, hard)
        resource.setrlimit(kind, (cap, cap))
    except (ValueError, OSError):
        pass  # not supported on this platform (e.g. RLIMIT_AS on macOS)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="image2mesh_imaging.sandbox")
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--max-bytes", type=int, default=Limits.max_bytes)
    parser.add_argument("--max-pixels", type=int, default=Limits.max_pixels)
    parser.add_argument("--min-short-side", type=int, default=Limits.min_short_side)
    parser.add_argument("--cpu-seconds", type=int, default=20)
    parser.add_argument("--memory-mb", type=int, default=1536)
    args = parser.parse_args(argv)

    _limit(resource.RLIMIT_CPU, args.cpu_seconds)
    _limit(resource.RLIMIT_AS, args.memory_mb * 1024 * 1024)
    _limit(resource.RLIMIT_FSIZE, 256 * 1024 * 1024)

    result = process(
        args.input,
        args.output_dir,
        Limits(
            max_bytes=args.max_bytes,
            max_pixels=args.max_pixels,
            min_short_side=args.min_short_side,
        ),
    )
    sys.stdout.write(result.model_dump_json())
    return 0


if __name__ == "__main__":
    sys.exit(main())
