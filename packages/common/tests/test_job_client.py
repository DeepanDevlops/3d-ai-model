"""The shared worker job loop against a scripted fake API (no network, no Redis)."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from image2mesh_common.job_client import JobApi, JobContext, WorkerConfig, WorkError, process
from image2mesh_contracts import CompleteBody, JobDispatch, WorkStage

JOB = "00000000-0000-4000-8000-000000000001"
TOKEN = "t" * 43
CLAIM = {
    "job_id": JOB,
    "stage": "inference",
    "attempt": 1,
    "lease_token": TOKEN,
    "lease_seconds": 60,
    "model_id": "mock-cube",
    "settings": {"longest_dimension_mm": 50},
    "inputs": [],
}


@dataclass
class FakeApi:
    answers: dict[str, tuple[int, dict[str, Any]]] = field(default_factory=dict)
    calls: list[tuple[str, dict[str, Any] | None]] = field(default_factory=list)

    def __call__(
        self, method: str, url: str, headers: dict[str, str], body: bytes | None
    ) -> tuple[int, bytes]:
        assert headers["Authorization"] == "Bearer worker-token"
        action = url.rsplit("/", 1)[-1]
        self.calls.append((action, json.loads(body) if body else None))
        status, payload = self.answers.get(action, (204, {}))
        return status, json.dumps(payload).encode()


def _error(code: str) -> tuple[int, dict[str, Any]]:
    return 409, {"error": {"code": code, "message": "x"}}


def _run(api: FakeApi, handler: Any) -> str:
    client = JobApi("http://api.test", "worker-token", api)
    config = WorkerConfig(WorkStage.INFERENCE, "w1", ("mock-cube",))
    return process(client, JobDispatch(job_id=JOB, stage=WorkStage.INFERENCE), config, handler)


def _ok(ctx: JobContext) -> CompleteBody:
    return CompleteBody(lease_token=ctx.token)


def test_completes_a_claimed_job() -> None:
    api = FakeApi({"claim": (200, CLAIM)})
    assert _run(api, _ok) == "completed"
    assert [c[0] for c in api.calls] == ["claim", "complete"]
    assert api.calls[0][1] == {"stage": "inference", "worker_id": "w1", "adapters": ["mock-cube"]}


def test_skips_a_job_someone_else_has() -> None:
    api = FakeApi({"claim": _error("JOB_ALREADY_CLAIMED")})
    assert _run(api, _ok) == "skipped:JOB_ALREADY_CLAIMED"
    assert [c[0] for c in api.calls] == ["claim"]


def test_work_error_is_reported_with_its_code() -> None:
    def broken(ctx: JobContext) -> CompleteBody:
        raise WorkError("ADAPTER_REJECTED", "nope", retryable=False)

    api = FakeApi({"claim": (200, CLAIM)})
    assert _run(api, broken) == "failed:ADAPTER_REJECTED"
    assert api.calls[-1] == (
        "fail",
        {"lease_token": TOKEN, "code": "ADAPTER_REJECTED", "message": "nope", "retryable": False},
    )


def test_crash_is_reported_as_retryable_without_details() -> None:
    def crash(ctx: JobContext) -> CompleteBody:
        raise RuntimeError("secret internal detail")

    api = FakeApi({"claim": (200, CLAIM)})
    assert _run(api, crash) == "failed:WORKER_ERROR"
    body = api.calls[-1][1]
    assert body is not None and body["retryable"] is True
    assert "secret" not in body["message"]


def test_lost_lease_drops_the_result() -> None:
    api = FakeApi({"claim": (200, CLAIM), "complete": _error("LEASE_LOST")})
    assert _run(api, _ok) == "dropped"
    assert [c[0] for c in api.calls] == ["claim", "complete"]  # no fail report


def test_wrong_queue_is_ignored() -> None:
    api = FakeApi()
    client = JobApi("http://api.test", "worker-token", api)
    config = WorkerConfig(WorkStage.GEOMETRY, "g1")
    dispatch = JobDispatch(job_id=JOB, stage=WorkStage.INFERENCE)
    assert process(client, dispatch, config, _ok) == "wrong_queue" and api.calls == []
