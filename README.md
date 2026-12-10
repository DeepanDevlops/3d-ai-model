# Image2Mesh AI

A multi-engine image-to-3D SaaS platform. It takes one to four labelled reference images and produces validated 3D assets, starting with printable binary STL.

> **Status: Phase 3 — secure image upload and input checks.** You can register, sign in, create projects, upload 1–4 labelled reference photos and see quality findings for them (heuristic checks, not guarantees), through the API or a minimal web UI. **Nothing in this repository generates 3D models yet.** The only inference adapter is `mock-cube`, a development-only stand-in that always returns a unit cube and is refused in production.

## Quick start (macOS Apple Silicon or any CPU-only machine, no GPU)
Needs Python 3.10+, Node 22.12+, and Docker Desktop running.
```bash
bash scripts/dev-setup.sh
```
```bash
bash scripts/dev.sh deps
```
```bash
bash scripts/dev.sh migrate
```
Then, in separate terminals: `bash scripts/dev.sh api`, `bash scripts/dev.sh inference`, `bash scripts/dev.sh geometry`, `bash scripts/dev.sh web`, and open http://127.0.0.1:3000.

Full details: [docs/DEVELOPMENT_SETUP.md](docs/DEVELOPMENT_SETUP.md).

## Verify
```bash
bash scripts/verify.sh
```
This runs the docs gate, lint, strict type checks, unit, integration and smoke tests for every part of the repo.

## Layout
| Path | Purpose |
|---|---|
| `apps/api` | FastAPI control plane (modular monolith) |
| `apps/web` | Next.js web app |
| `workers/inference` | Model adapters behind a versioned contract (GPU models run remotely only) |
| `workers/geometry` | Mesh analysis, repair and export (CPU, trimesh) |
| `packages/contracts` | Shared Pydantic contracts, generated JSON Schemas and OpenAPI |
| `packages/common` | Structured logging and worker heartbeats |
| `infra/docker` | Local PostgreSQL and Redis |
| `docs/` | Requirements, architecture, ADRs, traceability, phase reports |
| `scripts/` | Setup, run, verify and contract export |

## Start reading
1. `docs/phase-reports/PHASE_2_REPORT.md` — current status
2. `docs/ARCHITECTURE.md` — system design
3. `docs/DECISIONS.md` — resolved contradictions and open decisions
4. `docs/REQUIREMENT_TRACEABILITY.md` — every requirement mapped to a phase, module and tests

## Accuracy disclaimer
Photos do not contain hidden surfaces, exact depth or guaranteed scale. This product will never claim 100% reconstruction accuracy. Outputs come with a quality report that states their limits.
