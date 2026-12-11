"""The job state machine as data: every allowed and every forbidden transition (PRD §11)."""

from __future__ import annotations

import itertools

import pytest

from image2mesh_api.modules.jobs import state
from image2mesh_api.modules.jobs.models import JOB_STATUSES, TERMINAL, WORK_STAGES
from image2mesh_contracts import JobStatus, WorkStage

S = JobStatus
HAPPY_PATH = [
    S.CREATED,
    S.INPUT_VALIDATION,
    S.QUEUED,
    S.INFERENCE_RUNNING,
    S.GEOMETRY_PROCESSING,
    S.QUALITY_CHECK,
    S.EXPORTING,
    S.SUCCEEDED,
]
PAIRS = list(itertools.product(list(S), list(S)))


def test_database_and_contract_agree() -> None:
    assert set(JOB_STATUSES) == {s.value for s in S}
    assert set(TERMINAL) == {s.value for s in state.TERMINAL}
    assert set(WORK_STAGES) == {s.value for s in WorkStage}
    assert set(state.ALLOWED) == set(S)


def test_happy_path_is_allowed() -> None:
    for current, target in itertools.pairwise(HAPPY_PATH):
        state.check(current, target)


@pytest.mark.parametrize(("current", "target"), PAIRS, ids=lambda s: s.value)
def test_each_pair_is_allowed_or_refused(current: JobStatus, target: JobStatus) -> None:
    if target in state.ALLOWED[current]:
        state.check(current, target)
    else:
        with pytest.raises(state.IllegalTransitionError):
            state.check(current, target)


def test_finished_jobs_never_move_except_a_failed_retry() -> None:
    for done in state.TERMINAL - {S.FAILED}:
        assert state.ALLOWED[done] == frozenset()
    # A retry restarts the stage that failed, never skips ahead.
    assert state.ALLOWED[S.FAILED] == {state.STAGE_ENTRY[s] for s in WorkStage}


def test_no_skipping_stages() -> None:
    assert S.SUCCEEDED not in state.ALLOWED[S.QUEUED]
    assert S.GEOMETRY_PROCESSING not in state.ALLOWED[S.QUEUED]
    assert S.EXPORTING not in state.ALLOWED[S.GEOMETRY_PROCESSING]
    assert S.SUCCEEDED not in state.ALLOWED[S.QUALITY_CHECK]


def test_every_active_state_can_be_cancelled_and_failed() -> None:
    for status in set(S) - state.TERMINAL:
        assert {S.CANCELLED, S.FAILED} <= state.ALLOWED[status]


def test_a_lost_attempt_returns_to_the_start_of_its_stage() -> None:
    for status, stage in state.STAGE_OF.items():
        entry = state.STAGE_ENTRY[stage]
        if status is not entry:
            assert entry in state.ALLOWED[status], status


def test_print_gate_failure_is_not_user_retryable() -> None:
    assert "PRINT_GATE_FAILED" in state.NOT_RETRYABLE_BY_USER
    assert "LEASE_EXPIRED" not in state.NOT_RETRYABLE_BY_USER
