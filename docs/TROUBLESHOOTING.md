# Troubleshooting and Runbook

This is the operational runbook (the PRD's RUNBOOK.md, D-08). It grows as features land.

## Local development
| Symptom | Cause | Fix |
|---|---|---|
| `Cannot connect to the Docker daemon` | Docker Desktop is not running | Start Docker Desktop, then `bash scripts/dev.sh deps` |
| `ports are not available … 127.0.0.1:5432 … address already in use` | A local PostgreSQL already uses 5432 | Compose uses 5433 by default (D-23). If 5433 is also taken: `IMAGE2MESH_PG_PORT=5434 bash scripts/dev.sh deps` and update `DATABASE_URL` in `.env` |
| API exits with `error parsing value for field "cors_allowed_origins"` | A list value in `.env` lost its JSON quotes when the shell sourced it | Wrap list values in single quotes: `CORS_ALLOWED_ORIGINS='["http://localhost:3000"]'` (as in `.env.example`) |
| `/api/v1/health/ready` returns 503 | PostgreSQL or Redis unreachable | Check `docker compose -f infra/docker/compose.yaml ps`. The response names the component that is down. |
| Readiness shows `worker:inference` or `worker:geometry` as `degraded` | That worker is not running, or its heartbeat expired | Start it with `bash scripts/dev.sh inference` / `geometry`. Heartbeats arrive within one interval (5 s default). |
| Inference worker exits with `mock adapter 'mock-cube' cannot be enabled in production` | `APP_ENV=production` with a mock in `ENABLED_ADAPTERS` | Intended (POL-04). No real adapter exists before Phase 5. |
| Geometry worker exits with `trimesh self-test failed` or `no graph engines available` | Broken or partial geometry environment (scipy missing) | Re-run `bash scripts/dev-setup.sh` |
| `npm warn EBADENGINE … jsdom` | jsdom 30+ needs Node ≥22.22.2 | Keep jsdom at 29.1.1 (D-24) or upgrade Node |
| Starlette warns that `httpx` is deprecated for TestClient | Starlette now prefers `httpx2` | Already handled: dev requirements install `httpx2` |
| `head: Unknown option: 1` in shell scripts | XAMPP's Perl `head` shadows coreutils on PATH | Use `/usr/bin/head`, or move XAMPP's bin dir after `/usr/bin` |
| `master_prompt.txt` cannot be edited | File is owned by `root` | `sudo chown "$USER" master_prompt.txt` (only if you intend to edit it) |

## Accounts and database (Phase 2)
| Symptom | Cause | Fix |
|---|---|---|
| API errors with `relation "users" does not exist` | Migrations not applied | `bash scripts/dev.sh migrate` |
| Where is my verification / reset / invitation email? | Development mail sink | Open the newest `.eml` in `.devmail/` (or `MAIL_DIR`). Then POST the `token` value to `/api/v1/auth/verify-email` (or `/password-reset/confirm`, `/invitations/accept`); the web pages for these links are not built yet (D-34) |
| Login returns `EMAIL_NOT_VERIFIED` | Email link not used yet | Use the link, or POST `/api/v1/auth/verify-email/resend` |
| `RATE_LIMITED` while testing locally | Fixed-window limits in Redis | Wait for `Retry-After`, or clear dev limits: `docker compose -f infra/docker/compose.yaml exec redis redis-cli --scan --pattern 'image2mesh:rl:*'` and delete those keys |
| Auth endpoints return 503 `SERVICE_UNAVAILABLE` | Redis is down; rate limiting fails closed by design | Start Redis (`bash scripts/dev.sh deps`) |
| API refuses to start: `no production mail provider is configured` | `APP_ENV=production` with the dev mail sink | Intended (D-30) until a provider is approved |
| A user is locked out and needs disabling | Security incident | `UPDATE users SET status='disabled' WHERE email=...`. All their sessions stop working immediately. Record why in the incident log. |
| Need to see who did what | Audit log | `SELECT created_at, action, actor_user_id, target_type, target_id, request_id FROM audit_events WHERE workspace_id = ... ORDER BY created_at` (match `request_id` with API logs) |
| A migration failed in development | Schema or data conflict | Fix forward with a new revision. For local-only data, `downgrade -1` and re-run. Never edit an applied revision. |

## Health endpoints
- `GET /api/v1/health/live` — the process is up. Checks no dependencies.
- `GET /api/v1/health/ready` — PostgreSQL and Redis must answer (otherwise 503). Workers are reported but do not affect API readiness.

## Logs
Every service writes one JSON object per line to stdout, with `ts`, `level`, `service`, `logger`, `msg` and context fields such as `request_id`. The API returns `X-Request-ID` on every response, so you can match a user's error to the server log line. Logs never contain secrets or image content.

## Planned runbook sections
Stuck jobs and lease reclamation (4B), dead-letter handling (4B), disabling a model version (4), GPU worker OOM (5), restore from backup (11), incident response (11).
