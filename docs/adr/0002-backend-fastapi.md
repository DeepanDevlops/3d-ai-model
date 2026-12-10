# ADR-0002: Control-plane backend — Python FastAPI
- Status: Proposed, **needs user approval** (2026-12-10)
## Context
PRD §14/§20 leave the choice between FastAPI and Spring Boot open. The main goal stated across all documents is the AI product. The dev machine has 8 GB RAM.
## Decision
Python FastAPI modular monolith. Exact versions of FastAPI, the ORM, the migration tool (Alembic expected) and validation are verified against official docs and pinned in Phase 1.
## Alternatives
- Spring Boot plus Python workers: strong if a Java portfolio is a goal. It adds a second language toolchain and a JVM in an 8 GB dev budget. Contracts would need cross-language codegen from day one.
## Consequences
One language for API, workers and geometry. Shared Pydantic and JSON Schema contracts. The worker boundary stays process-level, so this decision does not merge workers into the API.
## Reversal cost
High after Phase 2. Decide before Phase 1.
