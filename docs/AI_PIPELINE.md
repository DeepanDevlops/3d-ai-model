# AI Pipeline and Job Lifecycle (planned)

## Pipeline stages (PRD §7)
| # | Stage | Where | Output / gate |
|---|---|---|---|
| 1 | Intake | control plane (input_qa) | Canonical safe image or rejection |
| 2 | Image QA | control plane, CPU | QA metrics plus warnings |
| 3 | View alignment / consistency | control plane or worker | Validated view bundle |
| 4 | Routing | control plane (routing) | Versioned route plan, NEED_MORE_INPUT or UNSUPPORTED |
| 5 | Reconstruction | inference worker | Raw mesh (immutable) plus provenance |
| 6 | Geometry conditioning | geometry worker | Derived candidate mesh |
| 7 | Purpose preparation (print: mm scale, holes, shells) | geometry worker | Candidate plus warnings |
| 8 | Quality gate | geometry worker | pass / warn / fail |
| 9 | Export | geometry worker | Validated artifacts plus checksum |
| 10 | Delivery | control plane | Preview, thumbnail, signed URL |

## Job state machine (PRD §11)
```
CREATED → INPUT_VALIDATION → QUEUED → INFERENCE_RUNNING → GEOMETRY_PROCESSING
        → QUALITY_CHECK → EXPORTING → SUCCEEDED
any non-terminal → FAILED | CANCELLED ;  QUEUED/… → EXPIRED (retention/timeout)
```
- Every transition is persisted together with a `job_stage` row.
- Leases: a worker claims a job with `lease_owner` and `lease_expires_at` and heartbeats. A sweeper reclaims expired leases (JOB-03).
- Retries: transient error codes only, bounded exponential backoff with jitter, max attempts per stage. Deterministic errors fail immediately (JOB-04).
- Exhausted jobs go to a dead-letter state visible to admins (JOB-05).
- Geometry retries reuse the stored raw mesh (JOB-08).
- Cancellation is a flag checked at safe checkpoints. GPU kernels may not stop instantly and the UI says so (JOB-07).

## UI status mapping (D-03)
| Backend | UI label |
|---|---|
| project with no job / uploads pending | Draft / Uploading |
| preflight running | Validating |
| CREATED, INPUT_VALIDATION, QUEUED | Queued |
| INFERENCE_RUNNING | Processing |
| GEOMETRY_PROCESSING | Repairing |
| QUALITY_CHECK, EXPORTING | Quality Check |
| SUCCEEDED | Ready |
| FAILED / CANCELLED / EXPIRED | Failed / Cancelled / Expired |

Progress is shown as the current stage plus indeterminate activity. There are no invented percentages.

## Multi-view strategy (ADR-0009)
Multi-view jobs route only to adapters whose registry entry declares genuine multi-view input with `capability_status=verified` (or experimental, clearly labelled). Several images sent to a single-view model are never called multi-view.
