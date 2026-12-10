#!/usr/bin/env bash
# One-time local setup: Python virtualenv with all packages (editable) + web dependencies.
# Safe to re-run. Needs: Python >= 3.10, Node >= 22.12, npm.
set -euo pipefail
cd "$(dirname "$0")/.."

PY=${PYTHON:-python3}
"$PY" -c 'import sys; assert sys.version_info >= (3, 10), "Python 3.10+ required"'

[[ -d .venv ]] || "$PY" -m venv .venv
.venv/bin/pip install --quiet --upgrade pip
.venv/bin/pip install --quiet \
  -e packages/contracts -e packages/common -e packages/imaging \
  -e apps/api -e workers/inference -e workers/geometry \
  -r requirements-dev.txt

(cd apps/web && npm ci --no-fund --no-audit)

[[ -f .env ]] || { cp .env.example .env; echo "Created .env from .env.example"; }
echo "Setup complete. Next: docker compose -f infra/docker/compose.yaml up -d"
