# Product Requirements (consolidated)

Extracted on 2026-12-10 from:
- **PRD** — `Image2Mesh_AI_PRD_Architecture_v1.docx` (v1.0, 10 Dec 2026)
- **PB** — `Image2Mesh_AI_Phased_Implementation_Playbook_v1_1.docx` (v1.1)
- **MP** — `master_prompt.txt`

Every requirement has a stable ID, which `REQUIREMENT_TRACEABILITY.md` maps to a phase, module and tests. Conflicts between sources are resolved in `DECISIONS.md` (D-xx references).

## 1. Accuracy and honesty policy (cross-cutting)
| ID | Requirement | Source |
|---|---|---|
| POL-01 | Never claim 100% reconstruction accuracy. Use measurable fidelity targets and disclose uncertainty. | PRD §2.1, PB intro, MP §12 |
| POL-02 | Enhancement must be optional and non-destructive, keep the original, and never claim to recover hidden geometry. | PRD §2, PB §2, MP §3.1 |
| POL-03 | Never claim multi-view for single-view models. Never loop a single-view model over several views and call it multi-view. | PRD §2.2, PB Ph6, MP §3.2 |
| POL-04 | Mock adapters are only for tests and dev, and must be clearly labelled. | PB §4, MP §3.2 |
| POL-05 | No fake progress, fake statuses, fabricated scores or hard-coded outputs in production paths. | PRD §3.3, PB §4, MP §4, §8 |
| POL-06 | Distinguish verified, experimental and unsupported capabilities in the UI and the registry. | MP §2 |
| POL-07 | Distinguish AI semantic segmentation from deterministic geometry-based separation. | MP §3.3, PB §3.4 |
| POL-08 | STL does not preserve names, colours, materials or hierarchy. Never imply otherwise. | PRD §8.2, PB §3.5, MP §3.5 |

## 2. Functional requirements (PRD §4)
| ID | Area | Requirement |
|---|---|---|
| FR-001 | Account | Register, sign in/out, verify email, reset password, revoke sessions. |
| FR-002 | Tenant isolation | Every project, job, asset and usage record belongs to a user/workspace. Authorization is enforced server-side. |
| FR-003 | Project | Create, rename, list, archive and delete projects. |
| FR-004 | Upload | Accept supported raster images within size and type limits. Reject malformed files and unsafe content. |
| FR-005 | Views | Support one image and up to four labelled views. Validate that roles are unique and that all views show the same subject. |
| FR-006 | Preflight | Check resolution, blur, crop, orientation, background, duplicates and view coverage. Return actionable warnings. |
| FR-007 | Settings | Choose target dimensions, quality preset, triangle budget and intent (purpose profile, D-05). |
| FR-008 | Job | Create an asynchronous job, queue it, track status, cancel where possible, retry safely and deduplicate repeat submissions. |
| FR-009 | Inference | Call model adapters with versioned inputs and capture model, checkpoint and runtime metadata. |
| FR-010 | Geometry | Clean up the mesh, normalize scale, retopologize/remesh/decimate, repair normals and validate. |
| FR-011 | Preview | Generate a browser-viewable preview and thumbnail with multi-angle inspection. |
| FR-012 | Quality report | Show metrics, warnings, failed checks and processing metadata. |
| FR-013 | Export | Generate binary STL in millimetres by default. Confirm scale and validate before delivery. |
| FR-014 | History | Keep job history and link source and output artifacts according to the retention policy. |
| FR-015 | Usage | Track compute seconds, queue attempts, storage, exports and plan limits. |
| FR-016 | Admin | Inspect jobs, retry or dead-letter them, disable a model version, and manage abuse and quotas. |
| FR-017 | Notifications | In-app status first. Email is optional and comes after the core workflow. |
| FR-018 | Audit | Record security-sensitive actions, billing events, model/version changes and admin actions. |

## 3. Non-functional requirements (PRD §5)
| ID | Area | Target |
|---|---|---|
| NFR-01 | Availability | Prototype: best effort. Beta: 99.5% for the control plane, excluding free-GPU outages. |
| NFR-02 | Latency | Responsive API and uploads. p50/p95 generation times are set from benchmark data, not invented. |
| NFR-03 | Scalability | Stateless API. Queue-based workers that scale per model/GPU class. |
| NFR-04 | Durability | Job state and artifact metadata are persisted. Storage has lifecycle and backup policies. |
| NFR-05 | Security | TLS, encryption at rest, signed URLs, least privilege, secret management, tenant authorization. |
| NFR-06 | Privacy | Explicit retention and deletion. Private by default. No training on uploads without opt-in. |
| NFR-07 | Observability | Structured logs, traces, metrics, stage timings, GPU memory, queue age, failure reasons. |
| NFR-08 | Maintainability | Typed contracts, migrations, adapter interface, CI tests, reproducible containers. |
| NFR-09 | Portability | Local and cloud workers share one container/runtime contract. |
| NFR-10 | Cost control | Quotas, concurrency caps, max image size and runtime, queue limits, worker auto-shutdown. |
| NFR-11 | Accessibility / responsive | Keyboard navigation, visible focus, screen-reader labels, responsive desktop/mobile layout (PRD §3.3, MP §8). |

## 4. Input intelligence (PRD §2.2, §7, PB §1.1, §2, Ph3, MP §3.1)
| ID | Requirement |
|---|---|
| IN-01 | Validate MIME, magic bytes, decoded dimensions, file size and decompression limits. Strip unsafe metadata. Normalize EXIF orientation and keep the original. |
| IN-02 | QA: resolution, blur, exposure/lighting, background clutter, crop/subject occupancy, occlusion, duplicates, transparency. |
| IN-03 | View roles must be explicit (front/back/left/right; top/bottom per D-04). Never assume upload order. |
| IN-04 | Detect inconsistent views (different object, changed pose, moved accessories, mirrored) and warn or block. |
| IN-05 | Classify the input type (clean single, poor single, multi-view, human/character, product/mechanical, artwork, transparent/reflective, screenshot/web image) and respond as PB §1.1 specifies. |
| IN-06 | If no subject classifier is installed, return an explicit UNKNOWN, never a fake prediction. |
| IN-07 | Tell the user when input is insufficient before any GPU spend, and request better views or measurements. |
| IN-08 | Users can override advisory warnings only, never safety or blocking errors. |

## 5. Engine registry and routing (PRD §7.1–7.2, PB §2.1–2.2, Ph4, MP §2, §3.2)
| ID | Requirement |
|---|---|
| ENG-01 | Adapter contract: `validate_capabilities`, `estimate_resources`, `generate`, `normalize_output`, `report_metadata`. |
| ENG-02 | Registry fields: model_id, version, adapter, input modes, max views, categories, purposes, min VRAM, runtime estimate, output types, texture support, geometry characteristics, checkpoint info, license id, commercial eligibility, known limitations, enabled, health, benchmark results/version, capability status (verified/experimental/unsupported). |
| ENG-03 | Router order: safety → user purpose/structure → quality and category (with uncertainty) → view sufficiency → filter by capability, licence and GPU → rank by benchmark, resources, queue age and cost → primary plus a compatible fallback → explain the choice. |
| ENG-04 | Router returns NEED_MORE_INPUT or UNSUPPORTED where appropriate. It never picks a disabled or unapproved model. |
| ENG-05 | Users may choose a compatible engine manually. |
| ENG-06 | Admins can enable/disable models and edit capabilities, with audit. A deprecation process lets in-flight jobs finish. |
| ENG-07 | Capture checkpoint hash, repo revision, licence id, runtime, peak VRAM, input hash and output checksum. |
| ENG-08 | Weights are fetched from an approved source at deploy or runtime and are never committed. |

## 6. Purpose profiles and structure (PB §1.2, §3, Ph4, Ph8, Ph9, MP §3.3–3.4)
| ID | Requirement |
|---|---|
| PUR-01 | 3D_PRINT: mm scale, watertight/manifold, self-intersection where supported, wall-thickness advisory, shell policy, STL. |
| PUR-02 | GAMING_REALTIME: polygon budget, topology, UV/material validation, LODs, GLB/glTF. Never claim rig-ready without skeleton and weights. |
| PUR-03 | WEBSITE_GLTF: GLB/glTF, compression and texture optimization where supported, polygon and file-size budgets. |
| PUR-04 | ANIMATION_RIGGING: deformation-friendly topology, pivots, hierarchy. Rigging only when genuinely implemented. |
| PUR-05 | AR_VR: performance, polygon and texture budgets, suitable formats, scale/orientation metadata. |
| PUR-06 | GENERAL_EDITABLE: named objects, transforms, hierarchy, material slots, provenance. |
| STR-01 | SINGLE_MESH |
| STR-02 | SEPARATE_PARTS (named parts) |
| STR-03 | HYBRID_ASSEMBLY |
| STR-04 | ARTICULATED_ASSEMBLY (later, only when supported) |
| ASM-01 | Assembly data contract (PB §3.3): parts with name, semantic label, mesh asset, local transform, parent, material slot, flags and connectors; assembly checks. |
| ASM-02 | Part tree: select, hide/show, isolate, rename, duplicate, delete, merge, split, move/rotate/scale/align/mirror/reset. Non-destructive revisions. |
| ASM-03 | Parts keep their world position when reparented. Hierarchy and transforms survive save and reload. |
| ASM-04 | Connector schema (peg/socket, magnet, screw, hinge, custom). Never auto-design tolerances without a printer/material profile. |

## 7. Geometry and quality (PRD §2.3, §8, PB Ph7)
| ID | Requirement |
|---|---|
| GEO-01 | Keep the raw mesh immutable. All operations are versioned, repeatable and create derived versions. |
| GEO-02 | Stages: parse, normalize coordinates, component analysis, degenerate-face removal, normal repair, hole detection/repair, remesh, feature-preserving smoothing, bounded decimation, budget checks, validation. |
| GEO-03 | Presets: Draft, Balanced, Detail, Custom. Topology targets are per purpose. |
| GEO-04 | Record before/after triangle count, components, bounds, boundary edges and non-manifold counts. Fail safely when shape change exceeds tolerance. |
| GEO-05 | Geometry controls: longest dimension or X/Y/Z in mm, aspect ratio locked by default, rotate/flip. |
| STL-01 | Binary STL parses and has at least one valid triangle. |
| STL-02 | Bounds are finite, non-zero and match requested dimensions within tolerance. |
| STL-03 | Normals are consistent or repaired. Degenerate faces are removed. |
| STL-04 | Open boundaries, non-manifold edges and disconnected shells are reported. |
| STL-05 | Strict print preset passes watertight/manifold checks, or shows a clear non-printable warning. |
| STL-06 | Triangle count and file size are within limits. |
| STL-07 | Store checksum, generator version, scale, units and job id. |
| EXP-01 | Single print mesh: one validated STL. |
| EXP-02 | Separate parts: one STL per part plus a manifest. A combined multi-shell STL is optional and must carry a slicer caveat. |
| EXP-03 | Every export is reopened with an independent parser and validated before it is offered. |
| EXP-04 | GLB/glTF is the internal preview. User export is for web/game later. 3MF is evaluated later. |
| QR-01 | Quality report: visual fidelity, topology, printability, efficiency, reliability (PRD §2.3 table). |

## 8. Jobs and reliability (PRD §11)
| ID | Requirement |
|---|---|
| JOB-01 | Durable state machine: CREATED → INPUT_VALIDATION → QUEUED → INFERENCE_RUNNING → GEOMETRY_PROCESSING → QUALITY_CHECK → EXPORTING → SUCCEEDED, with terminal FAILED, CANCELLED, EXPIRED. Every transition is persisted. |
| JOB-02 | At-least-once delivery. Workers are idempotent. |
| JOB-03 | Lease and heartbeat. Expired leases are reclaimed. |
| JOB-04 | Bounded exponential backoff with jitter. No retry for deterministic or invalid-input errors. |
| JOB-05 | Dead-letter queue with admin inspection. |
| JOB-06 | Stage errors carry a safe user message and internal diagnostics separately. |
| JOB-07 | Cooperative cancellation at safe checkpoints with cleanup. |
| JOB-08 | Inference and geometry retries are separate. Raw mesh is reused when only post-processing failed. |
| JOB-09 | Idempotency keys plus a ledger transaction prevent double charging. |
| JOB-10 | Max runtime, max attempts, per-workspace concurrency, queue retention and stale-job cleanup. |

## 9. Security, privacy, legal (PRD §12)
| ID | Requirement |
|---|---|
| SEC-01 | Private by default. Strict tenant authorization on every object and API. |
| SEC-02 | Upload validation (see IN-01). Scan where practical. Process untrusted files in constrained workers. |
| SEC-03 | Short-lived signed URLs. No public buckets. Encryption in transit and at rest. Never trust client object keys. |
| SEC-04 | GPU workers get scoped identities and no broad DB/admin credentials. Secret manager in production. |
| SEC-05 | Quotas, abuse detection, rate limits on upload and generation, account suspension, lifecycle rules. |
| SEC-06 | Terms covering image rights, output ownership, prohibited content and third-party model terms. Rights confirmation at upload. |
| SEC-07 | No training on user images without opt-in. |
| SEC-08 | Retention policy for sources, intermediates, outputs, logs and backups. Account deletion and export. Incident response before paid launch. |
| SEC-09 | Model licence review: SaaS/commercial use, territory, MAU thresholds, output terms, attribution. |
| SEC-10 | Never expose stack traces or secrets to users. Stable error codes. |

## 10. UX (PRD §3, PB §1.3, Ph10, MP §8)
| ID | Requirement |
|---|---|
| UX-01 | Screens: landing, auth, dashboard, new project/upload, input review, generation settings, job progress, result studio, export dialog, account, admin console. |
| UX-02 | UI status labels map to backend states (D-03). Progress shows real stages and indeterminate activity within a stage. |
| UX-03 | State survives refresh, logout and browser close. |
| UX-04 | Result studio: orbit/pan/zoom, standard views, wireframe, triangle count, dimensions, warnings, part tree, isolate, compare to references. |
| UX-05 | Rerun with a different preset without repeating inference where possible. Download. Delete with warning and retention explanation. |
| UX-06 | Show only features that are actually implemented. Mark experimental and unsupported clearly. |

## 11. Business, operations, deployment (PRD §13, §18, PB Ph11–12, MP §4, §7)
| ID | Requirement |
|---|---|
| OPS-01 | Zero-cost development: Mac for the control plane. Free GPU only for experiments, never as a hard dependency. |
| OPS-02 | No paid resources without explicit approval. Future AWS architecture is documented, not deployed. |
| OPS-03 | Usage metering (GPU seconds, CPU, storage GB-days, egress, exports). Successful and failed attempts are metered separately. |
| OPS-04 | Billing only after provider validation. Until then, a quota-ready architecture with no fake payments. |
| OPS-05 | Support bundle for failed jobs that excludes private images by default. |
| OPS-06 | Monitoring: API errors, queue depth/age, worker health, GPU memory, stage duration, cost per job, success rate. |
| OPS-07 | Backup/restore test, incident runbook, load tests, outage simulations (Phase 11). |
| OPS-08 | AWS: separate queues per model/GPU class, scale-to-zero, IAM, private networking, budget alerts, canary models (Phase 12). |

## 12. Benchmarking (PRD §16, MP §10)
| ID | Requirement |
|---|---|
| BEN-01 | Legally usable, versioned benchmark set with rights recorded, covering the PRD §16.1 categories. |
| BEN-02 | Metrics: Chamfer/point-to-surface, normal consistency, silhouette IoU per view, watertight pass rate, detail retention, blind review, p50/p95 time, cost per job, failure rate by category. |
| BEN-03 | Record model/checkpoint, hardware, settings, time, memory, geometry results, visual assessment and limitations. Never invent scores. |
| BEN-04 | No production-ready claim from one sample. Baseline of 50–100 objects before setting quality gates. |

## 13. Documentation (MP §11, PB §4)
| ID | Requirement |
|---|---|
| DOC-01 | Maintain the doc set listed in `CLAUDE.md` and `docs/`, plus ADRs, CHANGELOG and phase reports. |
| DOC-02 | Each feature documents what, why, how, contracts, config, failure cases, security, tests and limitations. |
