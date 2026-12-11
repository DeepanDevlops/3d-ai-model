#!/usr/bin/env bash
# Single regression entry point (docs/TESTING.md). Every phase runs this before and after changes.
#
#   bash scripts/verify.sh                   # everything, including Docker-backed integration + smoke
#   bash scripts/verify.sh --no-integration  # static checks + unit tests only (no Docker)
#
# Exits non-zero if any step fails. Prints a summary table at the end.
set -uo pipefail
cd "$(dirname "$0")/.."
ROOT=$(pwd)

INTEGRATION=1
[[ "${1:-}" == "--no-integration" ]] && INTEGRATION=0

PY=.venv/bin
[[ -x $PY/python ]] || { echo "Missing .venv: run bash scripts/dev-setup.sh"; exit 2; }

declare -a RESULTS=()
FAILED=0
step() {
  local name=$1; shift
  printf '\n=== %s\n' "$name"
  if "$@"; then RESULTS+=("PASS  $name"); else RESULTS+=("FAIL  $name"); FAILED=1; fi
}

# Separate Redis logical DBs keep tests and the smoke run away from developer data (DB 0).
TEST_DB_URL="postgresql://image2mesh:image2mesh_dev_only@127.0.0.1:5433/image2mesh"
TEST_REDIS_URL="redis://127.0.0.1:6379/15"
SMOKE_REDIS_URL="redis://127.0.0.1:6379/14"
SMOKE_DB_URL="postgresql://image2mesh:image2mesh_dev_only@127.0.0.1:5433/image2mesh_smoke"

phase0_docs()   { bash scripts/verify_phase0.sh >/tmp/image2mesh-phase0.log 2>&1 || { cat /tmp/image2mesh-phase0.log; return 1; }; tail -1 /tmp/image2mesh-phase0.log; }
py_format()     { $PY/ruff format --check .; }
py_lint()       { $PY/ruff check .; }
py_types()      { $PY/mypy packages/contracts/src packages/common/src packages/imaging/src apps/api/src apps/api/migrations workers/inference/src workers/geometry/src scripts tests/architecture \
                  packages/contracts/tests packages/common/tests packages/imaging/tests apps/api/tests workers/inference/tests workers/geometry/tests; }
contracts()     { $PY/python scripts/export_schemas.py --check && $PY/python scripts/export_openapi.py --check && echo "schemas and OpenAPI up to date"; }
py_unit()       { $PY/pytest -m "not integration" -q; }
web_lint()      { (cd apps/web && npm run --silent lint); }
web_types()     { (cd apps/web && npx tsc --noEmit); }
web_unit()      { (cd apps/web && npm test --silent); }

hygiene() {
  # Nothing git would commit may be an env file, key, weight, large mesh or >5 MB blob.
  local files bad=0
  files=$(git ls-files --cached --others --exclude-standard)
  if printf '%s\n' "$files" | grep -E '(^|/)\.env$|\.(safetensors|ckpt|pth|pt|pem|key|onnx)$'; then bad=1; fi
  if printf '%s\n' "$files" | grep -vE '^tests/fixtures/' | grep -E '\.(stl|glb|gltf|obj|ply|3mf)$'; then bad=1; fi
  while IFS= read -r f; do
    [[ -f "$f" ]] && [[ $(wc -c <"$f") -gt 5242880 ]] && { echo "large file: $f"; bad=1; }
  done <<<"$files"
  [[ $bad -eq 0 ]] && echo "no secrets, weights or large binaries would be committed"
  return $bad
}

compose_up() {
  docker compose -f infra/docker/compose.yaml up -d --wait
}

py_integration() {
  DATABASE_URL=$TEST_DB_URL REDIS_URL=$TEST_REDIS_URL $PY/pytest -m integration -q
}

web_build() { (cd apps/web && NEXT_TELEMETRY_DISABLED=1 npm run --silent build >/dev/null && echo "next build ok"); }

smoke() (
  # Runs in a subshell so its environment never leaks into other steps.
  # Loads .env.example exactly as scripts/dev.sh does, so the documented configuration is
  # what gets tested; only URLs/ports/timings are overridden to stay isolated from dev data.
  # Starts API, both workers and the built web app as independent processes, then checks:
  #   - API readiness reports both workers alive (heartbeats via Redis)
  #   - the web page renders that live status
  #   - a fresh database migrates with the documented alembic command
  #   - register / email link / login / project flow works through the dev mail sink
  #   - a mock job runs through the real worker processes to a downloadable, reopened STL
  local logdir pids=() ok=1 body="" page=""
  logdir=$(mktemp -d)
  set -a; . ./.env.example; set +a
  docker compose -f infra/docker/compose.yaml exec -T postgres psql -q -U image2mesh -d postgres \
    -c "DROP DATABASE IF EXISTS image2mesh_smoke WITH (FORCE)" -c "CREATE DATABASE image2mesh_smoke" || return 1
  export APP_ENV=development LOG_LEVEL=WARNING DATABASE_URL=$SMOKE_DB_URL REDIS_URL=$SMOKE_REDIS_URL MAIL_DIR=$logdir/mail STORAGE_DIR=$logdir/storage API_PUBLIC_URL=http://127.0.0.1:8765
  $PY/alembic -c apps/api/alembic.ini upgrade head >"$logdir/migrate.log" 2>&1 || { echo "migration failed"; cat "$logdir/migrate.log"; return 1; }
  echo "migrated empty smoke database to head"
  $PY/python -m image2mesh_api.maintenance sync-engines >"$logdir/sync.log" 2>&1 || { echo "engine sync failed"; cat "$logdir/sync.log"; return 1; }
  echo "engine catalogue synced: $(tail -1 "$logdir/sync.log")"
  export HEARTBEAT_INTERVAL_SECONDS=1 HEARTBEAT_TTL_SECONDS=3 API_BASE_URL=http://127.0.0.1:8765 API_INTERNAL_URL=http://127.0.0.1:8765
  $PY/uvicorn image2mesh_api.main:create_app --factory --host 127.0.0.1 --port 8765 >"$logdir/api.log" 2>&1 & pids+=($!)
  WORKER_ID=smoke-inference $PY/image2mesh-inference >"$logdir/inference.log" 2>&1 & pids+=($!)
  WORKER_ID=smoke-geometry $PY/image2mesh-geometry >"$logdir/geometry.log" 2>&1 & pids+=($!)
  $PY/python -m image2mesh_api.maintenance sweep-jobs --loop 1 >"$logdir/sweeper.log" 2>&1 & pids+=($!)
  (cd apps/web && NEXT_TELEMETRY_DISABLED=1 exec ./node_modules/.bin/next start --hostname 127.0.0.1 --port 8766) >"$logdir/web.log" 2>&1 & pids+=($!)
  for _ in $(seq 1 30); do
    body=$(curl -s http://127.0.0.1:8765/api/v1/health/ready || true)
    if [[ "$body" == *'"status":"ok","version"'* ]]; then ok=0; break; fi
    sleep 1
  done
  echo "ready response: ${body:-<none>}"
  if [[ $ok -eq 0 ]]; then
    $PY/python scripts/smoke_auth.py http://127.0.0.1:8765 "$logdir/mail" || ok=1
  fi
  if [[ $ok -eq 0 ]]; then
    for _ in $(seq 1 30); do page=$(curl -sf http://127.0.0.1:8766/ || true); [[ -n "$page" ]] && break; sleep 1; done
    # React SSR separates adjacent text nodes with <!-- --> markers; drop them before matching.
    page=${page//<!-- -->/}
    if [[ "$page" == *"API 0.1.0: OK"* && "$page" == *"worker:inference: OK"* && "$page" == *"worker:geometry: OK"* ]]; then
      echo "web page renders live status from the API"
    else
      echo "web page did not show live API status; visible text:"
      printf '%s' "$page" | sed 's/<[^>]*>/\n/g' | grep -E 'API|worker|postgres|redis' | /usr/bin/head -8
      ok=1
    fi
  fi
  # Workers' own --check mode must also pass on their own.
  $PY/image2mesh-inference --check >/dev/null 2>&1 || { echo "inference --check failed"; ok=1; }
  $PY/image2mesh-geometry --check >/dev/null 2>&1 || { echo "geometry --check failed"; ok=1; }
  # Production must refuse the mock adapter.
  # (with a private worker token, so the mock adapter is the only thing it can object to)
  if APP_ENV=production INFERENCE_WORKER_TOKEN=smoke-private-token-0123456789abcdefgh \
      $PY/image2mesh-inference --check >/dev/null 2>&1; then
    echo "inference worker accepted a mock adapter in production"; ok=1
  else echo "production correctly refuses mock adapter"; fi
  kill "${pids[@]}" 2>/dev/null; wait "${pids[@]}" 2>/dev/null
  for port in 8765 8766; do
    if lsof -nP -iTCP:$port -sTCP:LISTEN >/dev/null 2>&1; then echo "port $port still in use after stop"; ok=1; fi
  done
  if [[ $ok -ne 0 ]]; then echo "--- logs"; tail -n 20 "$logdir"/*.log; fi
  rm -rf "$logdir"
  return $ok
)

step "Phase 0 documentation gate" phase0_docs
step "Python format (ruff)" py_format
step "Python lint (ruff)" py_lint
step "Python types (mypy --strict)" py_types
step "Contracts and OpenAPI drift" contracts
step "Python unit tests" py_unit
step "Web lint (eslint)" web_lint
step "Web types (tsc)" web_types
step "Web unit tests (vitest)" web_unit
step "Repository hygiene" hygiene
if [[ $INTEGRATION -eq 1 ]]; then
  step "Start PostgreSQL + Redis (compose)" compose_up
  step "Python integration tests" py_integration
  step "Web production build" web_build
  step "Smoke: API + workers + web start independently" smoke
else
  RESULTS+=("SKIP  integration + smoke (--no-integration)")
fi

printf '\n=== Summary\n'
printf '%s\n' "${RESULTS[@]}"
if [[ $FAILED -eq 0 ]]; then echo "VERIFY: PASS"; else echo "VERIFY: FAIL"; fi
exit $FAILED
