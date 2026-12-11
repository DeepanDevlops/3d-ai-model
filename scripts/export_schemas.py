"""Write JSON Schemas for the public contracts into packages/contracts/schemas/.

Usage:  python scripts/export_schemas.py           # regenerate
        python scripts/export_schemas.py --check   # exit 1 if committed copies are stale
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from pydantic import BaseModel

from image2mesh_contracts import (
    AdapterMetadata,
    Claim,
    ClaimRequest,
    CompleteBody,
    EngineSpec,
    ErrorEnvelope,
    FailBody,
    HealthReport,
    ImageAnalysis,
    ImageRejection,
    JobDispatch,
    QualityReport,
    WorkerHeartbeat,
)

SCHEMA_DIR = Path(__file__).resolve().parent.parent / "packages" / "contracts" / "schemas"
MODELS: dict[str, type[BaseModel]] = {
    "adapter_metadata": AdapterMetadata,
    "engine_spec": EngineSpec,
    "job_claim": Claim,
    "job_claim_request": ClaimRequest,
    "job_complete": CompleteBody,
    "job_dispatch": JobDispatch,
    "job_fail": FailBody,
    "quality_report": QualityReport,
    "error_envelope": ErrorEnvelope,
    "health_report": HealthReport,
    "image_analysis": ImageAnalysis,
    "image_rejection": ImageRejection,
    "worker_heartbeat": WorkerHeartbeat,
}


def render() -> dict[str, str]:
    return {
        f"{name}.schema.json": json.dumps(model.model_json_schema(), indent=2, sort_keys=True)
        + "\n"
        for name, model in MODELS.items()
    }


def main(argv: list[str]) -> int:
    check = "--check" in argv
    stale: list[str] = []
    for filename, text in render().items():
        path = SCHEMA_DIR / filename
        if check:
            if not path.exists() or path.read_text() != text:
                stale.append(filename)
        else:
            path.write_text(text)
    if stale:
        print("Stale contract schemas (run scripts/export_schemas.py):", ", ".join(stale))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
