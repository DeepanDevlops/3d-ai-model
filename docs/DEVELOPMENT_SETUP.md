# Development Setup

Works on macOS Apple Silicon and needs **no GPU**: every AI path uses the clearly labelled `mock-cube` adapter. The same steps work on any CPU-only Linux or Intel Mac with the prerequisites below.

## Prerequisites (versions verified on the reference machine, 2026-12-10)
| Tool | Minimum | Reference machine |
|---|---|---|
| Python | 3.10 | 3.10.13 |
| Node.js | 22.12 | 22.19.0 (see D-24 for why jsdom is pinned to 29.x) |
| npm | bundled with Node | 11.6.2 |
| Docker Desktop (running) | Compose v2 | Docker 29.2.1, Compose 5.0.2 |

Reference machine: MacBook Air M1, 8 GB RAM, macOS 15.2. Compose caps PostgreSQL at 512 MB and Redis at 192 MB.

## First-time setup
```bash
bash scripts/dev-setup.sh
```
This creates `.venv/` with all Python packages installed in editable mode, runs `npm ci` in `apps/web`, and copies `.env.example` to `.env` if `.env` is missing. It takes about 30 seconds when caches are warm.

## Run everything (one terminal per service)
```bash
bash scripts/dev.sh deps
```
```bash
bash scripts/dev.sh migrate
```
```bash
bash scripts/dev.sh api
```
```bash
bash scripts/dev.sh inference
```
```bash
bash scripts/dev.sh geometry
```
```bash
bash scripts/dev.sh sweeper
```
```bash
bash scripts/dev.sh web
```
- Web: http://127.0.0.1:3000 shows live system status read from the API, with links to sign in and to projects. Verification emails are written to `.devmail/`; open the link in the `.eml` file. Uploaded files go to `.storage/` (git-ignored).
- Clean up expired uploads and retry pending file deletions: `bash scripts/dev.sh cleanup`.
- `migrate` also syncs the engine catalogue into the registry (all engines start **disabled**). To try routing locally, make your account a platform admin and enable the development mock:
  `.venv/bin/python -m image2mesh_api.admin_cli grant you@example.com` (with `.env` loaded), then `PATCH /api/v1/admin/engines/mock-cube` with `{"revision": 1, "enabled": true}` in `/api/docs`. The project page's "Check route" then picks `mock-cube` while the inference worker runs, and "Start 3D print job" runs the mock job through both workers to a 3D preview and an STL download. The mock always returns a cube: it tests the pipeline, not reconstruction.
- The sweeper recovers jobs whose worker died (lease expiry), expires stale jobs and re-sends lost queue messages. Without it a job whose worker crashes stays where it was until the sweeper runs. Workers reach the API at `API_INTERNAL_URL` with the built-in development worker tokens (D-49).
- API: http://127.0.0.1:8000/api/v1/health/ready, with interactive docs at http://127.0.0.1:8000/api/docs (disabled when `APP_ENV=production`).
- Accounts: register at `POST /api/v1/auth/register`. The verification email lands in `.devmail/` as an `.eml` file; POST its token to `/api/v1/auth/verify-email`, then log in. The interactive docs at `/api/docs` are the easiest client until the web screens exist (D-34).
- Each service starts and stops on its own. Readiness reports a worker as `degraded` until its heartbeat arrives (within about 5 s).

Stop the dependencies with:
```bash
docker compose -f infra/docker/compose.yaml down
```

## Verify (the regression suite for every phase)
```bash
bash scripts/verify.sh
```
Use `--no-integration` to skip the Docker-backed steps. See `docs/TESTING.md`.

## Ports
| Service | Host port | Override |
|---|---|---|
| PostgreSQL (container) | 5433 | `IMAGE2MESH_PG_PORT` (5432 is often taken by a local PostgreSQL, D-23) |
| Redis (container) | 6379 | `IMAGE2MESH_REDIS_PORT` |
| API | 8000 | edit `scripts/dev.sh` |
| Web | 3000 | edit `apps/web/package.json` |
| Smoke test (verify.sh) | 8765 API, 8766 web | — |

Redis logical databases: 0 for development, 13–15 for tests and the smoke test, so they never touch development data.

## Configuration
All settings come from environment variables (`.env` is loaded by `scripts/dev.sh`). See `.env.example` for every key. List values are JSON wrapped in single quotes, so that shells sourcing the file keep the inner quotes. `.env` is git-ignored. Never put production secrets in it.

## Known environment quirk
On this machine `head` resolves first to XAMPP's Perl HTTP client (`/Applications/XAMPP/xamppfiles/bin/head`). Repo scripts use `/usr/bin/head` explicitly.
