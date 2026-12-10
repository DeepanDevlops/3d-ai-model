# ADR-0001: Documentation governance and phase numbering
- Status: Proposed (2026-12-10)
## Context
The PRD, Playbook and master prompt use different phase numbers and document names (D-01, D-08).
## Decision
Playbook phase numbering is authoritative (the master prompt mandates it). Doc names follow master prompt §11 plus the Playbook's IMPLEMENTATION_PLAN.md and DECISIONS.md. ADRs live in `docs/adr/`. Each phase ends with `docs/phase-reports/PHASE_<N>_REPORT.md`.
## Alternatives
PRD numbering: rejected because the master prompt says the playbook defines phases.
## Consequences
The PRD's acceptance criteria are carried over through the mapping in IMPLEMENTATION_PLAN.md.
