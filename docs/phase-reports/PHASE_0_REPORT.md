# Phase 0 Report — Repository inspection and architecture lock

Date: 2026-12-10

## 1. Phase objective
Establish the baseline without writing product features: inspect the repo, read the specs, extract requirements, verify key technology and model claims, resolve contradictions, lock the proposed architecture, create the docs, ADRs and traceability, and define verification.

## 2. Repository findings
| Item | Finding |
|---|---|
| Initial contents | `Image2Mesh_AI_PRD_Architecture_v1.docx` (60 KB), `Image2Mesh_AI_Phased_Implementation_Playbook_v1_1.docx` (53 KB), `master_prompt.txt` (19 KB, owned by `root`) |
| Code, tests, CI | None existed. No baseline tests to run. |
| Git | Initialized in this session on `main`. The user committed the three source files (`5c62c1a`). Phase 0 deliverables are not yet committed. |
| Specs read | **Both read completely**, converted with macOS `textutil`: PRD 662 lines / 5,488 words; Playbook 273 lines / 4,206 words. Master prompt read fully (585 lines). |

## 3. Requirements covered
All requirements were extracted to `docs/PRODUCT_REQUIREMENTS.md` with stable IDs (POL, FR-001…018, NFR-01…11, IN, ENG, PUR, STR, ASM, GEO, STL, EXP, QR, JOB, SEC, UX, OPS, BEN, DOC). **124 IDs** are mapped to phase, module and planned tests in `docs/REQUIREMENT_TRACEABILITY.md`.
Status: DOC-01 is **Done**. 12 are **Documented** (design artifact exists), 2 are **Open** pending decisions and 109 are **Planned**. **No product functionality is implemented** (correct for Phase 0).

## 4. Files created
`CLAUDE.md`, `README.md`, `CHANGELOG.md`, `.gitignore`, `scripts/verify_phase0.sh`, `docs/{PRODUCT_REQUIREMENTS, ARCHITECTURE, REQUIREMENT_TRACEABILITY, API, DATABASE, AI_ENGINE_REGISTRY, AI_PIPELINE, GEOMETRY_PROCESSING, SCENE_AND_ASSEMBLY, SECURITY, TESTING, DEPLOYMENT, DEVELOPMENT_SETUP, TROUBLESHOOTING, IMPLEMENTATION_PLAN, DECISIONS}.md`, `docs/adr/README.md` and `0001`–`0010`, this report. The source documents were not modified.

## 5. Architecture decisions (all Proposed — see `docs/adr/`)
- FastAPI modular-monolith control plane (ADR-0002, **needs approval**).
- Separate inference (GPU, remote) and geometry (CPU, local) workers (ADR-0003).
- PostgreSQL for all durable state including leases. Redis for dispatch only (ADR-0004).
- Versioned adapter contract and registry with licence, territory and capability-status gating (ADR-0005).
- trimesh first. GPL tools (PyMeshLab, Blender) only after licence review (ADR-0006).
- Scene JSON plus GLB preview plus binary STL export (ADR-0007/0008).
- Multi-view only through genuinely multi-view models (ADR-0009).
- Zero-cost, GPU-free dev and CI. Manual free-GPU benchmark spikes (ADR-0010).

## 6. Dependencies added
None.

## 7. Technology and model verification (official sources, fetched 2026-12-10)
| Claim in PRD | Result |
|---|---|
| TRELLIS needs 16 GB+ NVIDIA | **Confirmed** ("at least 16GB"). Tested only on Linux. MIT. Multi-image is a "tuning-free algorithm", so it is **experimental, not trained multi-view**. |
| TRELLIS.2 is a separate family | **Confirmed.** Needs ≥24 GB NVIDIA and Linux. Single checkpoint `TRELLIS.2-4B`. Multi-image not stated. |
| Hunyuan3D-2.1: 10 / 21 / 29 GB | **Confirmed.** Licence **excludes EU, UK, South Korea**, needs a separate licence above 1M MAU, and forbids using outputs to improve other AI models. |
| Hunyuan3D-2mv multi-view availability | **Exists** (`tencent/Hunyuan3D-2mv`, 1.1B). Card says "finetuned … to support multiview controlled shape generation". Shape only. Example uses front/left/back. **VRAM and full licence text not verified.** |
| TripoSR low-resource baseline | **Confirmed.** About 6 GB VRAM. MIT stated for code and pretrained models. Single image. CPU support not stated. |
| Colab free is not guaranteed | **Confirmed.** Also, free tier disallows remote-control and "distributed computing workers", so it can be used only for manual benchmark sessions. |
| trimesh capabilities | **Confirmed.** MIT, Python ≥3.10, STL/GLB I/O, `is_watertight`, `split`. |
| PyMeshLab | **GPL-3.0.** arm64 wheels not stated, so it needs an install test. |
Not verified yet (listed in AI_ENGINE_REGISTRY.md): Hugging Face weight licences for TRELLIS and TRELLIS.2, the full Hunyuan 2mv licence, 2mv VRAM and accepted view keys, and the TripoSR output format.

## 8. Commands executed
```bash
git init -b main
ls -la
textutil -convert txt -output <scratchpad>/<name>.txt <name>.docx   # both specs
wc -lw <scratchpad>/*.txt
sw_vers; uname -m; sysctl -n hw.memsize
python3/node/npm/docker/java/git --version   # see DEVELOPMENT_SETUP.md
bash scripts/verify_phase0.sh
# negative test: copy docs to scratchpad, inject an untraced FR id, a missing ADR number, an undefined decision id, a misspelled profile name and a fake token → run gate
```

## 9. Tests executed and actual results
- Existing test baseline: **none** (no code in the repo).
- `scripts/verify_phase0.sh` before this report existed: FAIL, with the single expected failure "missing PHASE_0_REPORT.md". Every other check passed.
- Negative test of the gate: all 5 injected faults were reported as FAIL (untraced requirement, missing ADR, undefined decision, variant spelling, secret pattern).
- Final run after this report: see §15.

## 10. Known defects
None in the deliverables. Environment note: XAMPP's Perl `head` shadows coreutils on PATH (documented in TROUBLESHOOTING.md).

## 11. Security considerations
No runtime surface yet. `.gitignore` blocks `.env`, keys, weights and meshes. The gate scans for secret patterns. Licence risks are recorded (D-17).

## 12. Documentation updated
Everything listed in §4.

## 13. Manual verification steps
1. Run `bash scripts/verify_phase0.sh` and expect `PHASE 0 VERIFICATION: PASS`.
2. Read `docs/DECISIONS.md` and approve or amend the items marked **Needs approval**.
3. Check that `docs/ARCHITECTURE.md` matches your intent for the stack.

## 14. Key risks
| Risk | Severity | Mitigation |
|---|---|---|
| Hunyuan licence excludes EU/UK/South Korea. 2mv is the strongest genuine multi-view candidate. | High (product) | Decide target markets. Territory gating in router. Keep TRELLIS (experimental) and others as alternatives. |
| All quality models need 6–24+ GB NVIDIA. The local Mac cannot run them. | High (schedule) | Mock-first dev. Manual free-GPU benchmark sessions. Paid GPU only with approval. |
| Free GPU terms forbid using Colab as a live worker | Medium | Use Colab for benchmarks only. A live demo worker needs a provider whose terms allow it (to be decided before Phase 5). |
| 8 GB RAM for Docker, Next.js, API and workers | Medium | Memory caps, FastAPI (no JVM), run only needed services. |
| GPL geometry tools | Medium | trimesh first. Legal review before PyMeshLab or Blender. |
| Phase plan gap (no mock job slice before Phase 5) | Medium | Proposed Phase 4B (D-07). |
| Single-view inference of hidden geometry | Inherent | Uncertainty disclosure, multi-view path, quality report. |

## 15. Final verification and status
```
$ bash scripts/verify_phase0.sh
[1]–[8] all checks: 60 PASS lines, 0 FAIL
  PASS  124 requirement IDs traced
PHASE 0 VERIFICATION: PASS        (exit code 0)
```
A first run before §4/§9 wording fixes FAILED because this report quoted the negative-test tokens literally and the gate correctly flagged them. The wording was fixed and the gate re-run as above.
**Final status: PASS.** Documentation and architecture are complete and internally consistent according to the automated gate. This PASS covers Playbook Phase 0 only. The PRD's "one candidate runs on a GPU" criterion is deliberately moved to the Phase 5 entry gate (D-02).

## 16. Decisions and approvals
**Decided by the user on 2026-12-10**
- Backend: **FastAPI** (ADR-0002 Accepted, D-10).
- Primary reconstruction model: **Microsoft TRELLIS**, `TRELLIS-image-large` (ADR-0011, D-21). Its weights are tagged MIT on Hugging Face. Hunyuan is deferred, so the territory risk (D-17) is off the critical path.

**Still needs your approval before Phase 1**
1. **Approve Phase 0** and give the go-ahead to start Phase 1 (monorepo skeleton).
2. **Insert Phase 4B**, the mock end-to-end job slice (D-07).
3. **Primary customer and object class** (D-16). Proposed: hobbyist/figurine makers, human/character figurines first.

**Needed later (not blocking Phase 1)**
- Phase 5 entry: approve a remote Linux NVIDIA GPU (≥16 GB) spike for TRELLIS (ADR-0011).
- Before Phase 6: how to handle multi-view, given that TRELLIS multi-image is experimental (ADR-0009).
- Before launch: TRELLIS submodule licences, target markets, retention (D-19), printer constraints (D-20), AR/VR formats (D-14).
