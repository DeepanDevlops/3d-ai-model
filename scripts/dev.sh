#!/usr/bin/env bash
# Run one service in the foreground with .env loaded. Each runs independently.
#
#   bash scripts/dev.sh deps        # start PostgreSQL + Redis (Docker), wait until healthy
#   bash scripts/dev.sh migrate     # apply database migrations, then sync the engine catalogue
#   bash scripts/dev.sh cleanup     # expire stale uploads, delete files marked for purging
#   bash scripts/dev.sh api         # FastAPI on http://127.0.0.1:8000 (auto-reload)
#   bash scripts/dev.sh inference   # inference worker (mock adapters only)
#   bash scripts/dev.sh geometry    # geometry worker
#   bash scripts/dev.sh sweeper     # job sweeper: lease recovery, expiry, re-dispatch (every 5 s)
#   bash scripts/dev.sh web         # Next.js on http://127.0.0.1:3000
set -euo pipefail
cd "$(dirname "$0")/.."

[[ -f .env ]] || { cp .env.example .env; echo "Created .env from .env.example"; }
set -a
# shellcheck disable=SC1091
. ./.env
set +a

case "${1:-}" in
  deps)      exec docker compose -f infra/docker/compose.yaml up -d --wait ;;
  migrate)   .venv/bin/alembic -c apps/api/alembic.ini upgrade head \
               && exec .venv/bin/python -m image2mesh_api.maintenance sync-engines ;;
  cleanup)   exec .venv/bin/python -m image2mesh_api.maintenance cleanup ;;
  api)       exec .venv/bin/uvicorn image2mesh_api.main:create_app --factory \
               --host 127.0.0.1 --port 8000 --reload \
               --reload-dir apps/api/src --reload-dir packages/contracts/src --reload-dir packages/common/src ;;
  inference) exec .venv/bin/image2mesh-inference ;;
  geometry)  exec .venv/bin/image2mesh-geometry ;;
  sweeper)   exec .venv/bin/python -m image2mesh_api.maintenance sweep-jobs --loop 5 ;;
  web)       cd apps/web && exec npm run dev ;;
  *) echo "usage: $0 deps|migrate|cleanup|api|inference|geometry|sweeper|web" >&2; exit 2 ;;
esac
