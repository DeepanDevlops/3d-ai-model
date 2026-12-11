"""The job state machine as data (PRD §11). Every transition the code makes is checked here,
and ``test_job_state.py`` tests every allowed and every forbidden pair.

    CREATED -> INPUT_VALIDATION -> QUEUED -> INFERENCE_RUNNING -> GEOMETRY_PROCESSING
            -> QUALITY_CHECK -> EXPORTING -> SUCCEEDED
    terminal alternatives: FAILED, CANCELLED, EXPIRED

A failed or lost attempt goes back to the start of its work stage (QUEUED for inference,
GEOMETRY_PROCESSING for geometry) while attempts remain. FAILED can be retried by the user or
an admin, which also goes back to the start of the failed stage.
"""

from __future__ import annotations

from image2mesh_contracts import JobStatus, WorkStage

S = JobStatus

TERMINAL: frozenset[JobStatus] = frozenset({S.SUCCEEDED, S.FAILED, S.CANCELLED, S.EXPIRED})

_ALWAYS = {S.CANCELLED, S.FAILED}

ALLOWED: dict[JobStatus, frozenset[JobStatus]] = {
    S.CREATED: frozenset({S.INPUT_VALIDATION, *_ALWAYS}),
    S.INPUT_VALIDATION: frozenset({S.QUEUED, *_ALWAYS}),
    S.QUEUED: frozenset({S.INFERENCE_RUNNING, S.EXPIRED, *_ALWAYS}),
    S.INFERENCE_RUNNING: frozenset({S.GEOMETRY_PROCESSING, S.QUEUED, *_ALWAYS}),
    # GEOMETRY_PROCESSING -> GEOMETRY_PROCESSING: a geometry attempt is re-queued.
    S.GEOMETRY_PROCESSING: frozenset({S.QUALITY_CHECK, S.GEOMETRY_PROCESSING, S.EXPIRED, *_ALWAYS}),
    S.QUALITY_CHECK: frozenset({S.EXPORTING, S.GEOMETRY_PROCESSING, *_ALWAYS}),
    S.EXPORTING: frozenset({S.SUCCEEDED, S.GEOMETRY_PROCESSING, *_ALWAYS}),
    S.SUCCEEDED: frozenset(),
    S.CANCELLED: frozenset(),
    S.EXPIRED: frozenset(),
    # Retry of a failed job restarts its failed stage.
    S.FAILED: frozenset({S.QUEUED, S.GEOMETRY_PROCESSING}),
}

STAGE_OF: dict[JobStatus, WorkStage] = {
    S.QUEUED: WorkStage.INFERENCE,
    S.INFERENCE_RUNNING: WorkStage.INFERENCE,
    S.GEOMETRY_PROCESSING: WorkStage.GEOMETRY,
    S.QUALITY_CHECK: WorkStage.GEOMETRY,
    S.EXPORTING: WorkStage.GEOMETRY,
}

STAGE_ENTRY: dict[WorkStage, JobStatus] = {
    WorkStage.INFERENCE: S.QUEUED,
    WorkStage.GEOMETRY: S.GEOMETRY_PROCESSING,
}

# Failure codes that can never succeed by trying again with the same inputs and settings.
NOT_RETRYABLE_BY_USER = frozenset(
    {"PRINT_GATE_FAILED", "INPUT_GONE", "INPUT_INTEGRITY", "ADAPTER_REJECTED", "PROJECT_DELETED"}
)


class IllegalTransitionError(RuntimeError):
    pass


def check(current: JobStatus, target: JobStatus) -> None:
    if target not in ALLOWED[current]:
        raise IllegalTransitionError(f"{current.value} -> {target.value} is not allowed")
