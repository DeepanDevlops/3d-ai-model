# Image2Mesh AI

A multi-engine image-to-3D SaaS platform. It takes one to four labelled reference images and produces validated 3D assets, starting with printable binary STL.

> **Status: Phase 0 — architecture baseline only.** There is no runnable application yet. Nothing in this repository generates 3D models today.

## What is here
| Path | Purpose |
|---|---|
| `Image2Mesh_AI_PRD_Architecture_v1.docx` | Product requirements and architecture (source of truth) |
| `Image2Mesh_AI_Phased_Implementation_Playbook_v1_1.docx` | Phase plan (source of truth for phase order) |
| `master_prompt.txt` | Engineering brief for the build |
| `CLAUDE.md` | Rules for AI-assisted development in this repo |
| `docs/` | Requirements, architecture, ADRs, traceability, phase reports |
| `scripts/verify_phase0.sh` | Phase 0 documentation consistency gate |

## Start reading
1. `docs/phase-reports/PHASE_0_REPORT.md` — current status and what needs approval
2. `docs/ARCHITECTURE.md` — proposed system design
3. `docs/DECISIONS.md` — contradictions between the source documents and how they are resolved
4. `docs/REQUIREMENT_TRACEABILITY.md` — every requirement mapped to a phase, module and tests

## Verify
```bash
bash scripts/verify_phase0.sh
```

## Accuracy disclaimer
Photos do not contain hidden surfaces, exact depth or guaranteed scale. This product will never claim 100% reconstruction accuracy. Outputs come with a quality report that states their limits.
