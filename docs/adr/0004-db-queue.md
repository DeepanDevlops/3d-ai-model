# ADR-0004: PostgreSQL source of truth, Redis dispatch, DB-backed leases
- Status: Proposed
## Decision
PostgreSQL holds all durable state, including job status, stage history, leases and idempotency keys. Redis carries dispatch messages (job id plus stage) and cache only. Losing Redis must never lose a job: a sweeper re-enqueues QUEUED jobs and jobs with expired leases from the DB.
## Open item (Phase 1)
Queue library: RQ vs Celery vs a thin custom consumer. Choose after checking official docs for acks/visibility semantics. Because leases live in Postgres, the library only needs at-least-once delivery.
## Future
SQS per model/GPU class on AWS (Phase 12), behind the same dispatch interface.
