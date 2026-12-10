"""Write the API's OpenAPI document to packages/contracts/openapi/api-v1.json.

Usage:  python scripts/export_openapi.py           # regenerate
        python scripts/export_openapi.py --check   # exit 1 if the committed copy is stale
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from pydantic import SecretStr

from image2mesh_api.config import Settings
from image2mesh_api.main import create_app

OUT = Path(__file__).resolve().parent.parent / "packages" / "contracts" / "openapi" / "api-v1.json"


def render() -> str:
    # Placeholder URLs: building the schema never connects to anything.
    settings = Settings(
        app_env="development",
        database_url=SecretStr("postgresql://schema-export"),
        redis_url=SecretStr("redis://schema-export"),
    )
    spec = create_app(settings).openapi()
    return json.dumps(spec, indent=2, sort_keys=True) + "\n"


def main(argv: list[str]) -> int:
    text = render()
    if "--check" in argv:
        if not OUT.exists() or OUT.read_text() != text:
            print("Stale OpenAPI document (run scripts/export_openapi.py)")
            return 1
        return 0
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
