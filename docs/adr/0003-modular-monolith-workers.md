# ADR-0003: Modular monolith plus separate workers
- Status: Proposed
## Decision
One deployable control plane with internal modules (ARCHITECTURE.md §2). Inference and geometry run as separate deployable worker processes and images. No inference or heavy geometry inside HTTP handlers.
## Why
GPU and CPU-heavy work have different hardware, scaling, security and failure profiles (PRD §6.1). Microservices for the control plane are premature.
## Consequences
Needs a job/worker contract (packages/contracts) and an internal worker API. Module boundaries are enforced by an import check in CI (Phase 1).
