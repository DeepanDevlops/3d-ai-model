"""Workers' side of the internal jobs API (D-22, D-49) and the shared job loop (D-50).

Workers hold no database credentials. They pop dispatch hints from a Redis list, then do
everything else over HTTP with a per-worker-kind bearer token:

    claim -> (heartbeat every lease/3 in a background thread) -> work -> complete | fail

Only the standard library is used for HTTP (no new dependency). The transport is
injectable so tests can drive a worker against an in-process API.
"""

from __future__ import annotations

import hashlib
import json
import logging
import shutil
import tempfile
import threading
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from pydantic import BaseModel
from redis import Redis

from image2mesh_contracts import (
    Claim,
    ClaimRequest,
    CompleteBody,
    FailBody,
    JobDispatch,
    JobStatus,
    LeaseBody,
    LeaseState,
    ProgressBody,
    WorkStage,
)

logger = logging.getLogger(__name__)

# Answers that mean "this work is no longer yours": drop it quietly.
DROP_CODES = frozenset(
    {
        "JOB_NOT_ACTIVE",
        "LEASE_LOST",
        "JOB_ALREADY_CLAIMED",
        "WRONG_STAGE",
        "JOB_NOT_DUE",
        "JOB_NOT_FOUND",
        "ADAPTER_NOT_SERVED",
    }
)


class Transport(Protocol):
    def __call__(
        self, method: str, url: str, headers: dict[str, str], body: bytes | None
    ) -> tuple[int, bytes]: ...


def urllib_transport(timeout: float) -> Transport:
    def send(
        method: str, url: str, headers: dict[str, str], body: bytes | None
    ) -> tuple[int, bytes]:
        if not url.startswith(("http://", "https://")):
            msg = "only http(s) URLs are allowed"
            raise ValueError(msg)
        request = urllib.request.Request(url, data=body, headers=headers, method=method)  # noqa: S310 - scheme checked above
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - scheme checked above
                return int(response.status), bytes(response.read())
        except urllib.error.HTTPError as exc:
            return int(exc.code), exc.read()

    return send


class ApiError(RuntimeError):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(f"{status} {code}: {message}")
        self.status = status
        self.code = code

    @property
    def drop(self) -> bool:
        return self.code in DROP_CODES


class WorkError(RuntimeError):
    """A stage failure with a stable code and a user-safe message."""

    def __init__(self, code: str, message: str, *, retryable: bool) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
        self.retryable = retryable


class LeaseLostError(RuntimeError):
    pass


@dataclass
class JobApi:
    base_url: str
    token: str
    transport: Transport

    def _call(
        self,
        method: str,
        path: str,
        body: BaseModel | None = None,
        *,
        raw: bytes | None = None,
        extra: dict[str, str] | None = None,
    ) -> bytes:
        headers = {"Authorization": f"Bearer {self.token}", **(extra or {})}
        data = raw
        if body is not None:
            data = body.model_dump_json().encode()
            headers["Content-Type"] = "application/json"
        status, content = self.transport(method, self.base_url.rstrip("/") + path, headers, data)
        if status >= 400:
            code, message = "HTTP_ERROR", content[:200].decode("utf-8", "replace")
            try:
                error = json.loads(content)["error"]
                code, message = str(error["code"]), str(error["message"])
            except (ValueError, KeyError, TypeError):
                pass
            raise ApiError(status, code, message)
        return content

    def claim(self, job_id: str, request: ClaimRequest) -> Claim:
        return Claim.model_validate_json(
            self._call("POST", f"/internal/v1/jobs/{job_id}/claim", request)
        )

    def heartbeat(self, job_id: str, lease_token: str) -> LeaseState:
        body = LeaseBody(lease_token=lease_token)
        return LeaseState.model_validate_json(
            self._call("POST", f"/internal/v1/jobs/{job_id}/heartbeat", body)
        )

    def progress(self, job_id: str, lease_token: str, status: JobStatus) -> None:
        body = ProgressBody.model_validate({"lease_token": lease_token, "status": status})
        self._call("POST", f"/internal/v1/jobs/{job_id}/progress", body)

    def put_artifact(self, job_id: str, lease_token: str, name: str, path: Path) -> None:
        self._call(
            "PUT",
            f"/internal/v1/jobs/{job_id}/artifacts/{name}",
            raw=path.read_bytes(),
            extra={"X-Lease-Token": lease_token, "Content-Type": "application/octet-stream"},
        )

    def complete(self, job_id: str, body: CompleteBody) -> None:
        self._call("POST", f"/internal/v1/jobs/{job_id}/complete", body)

    def fail(self, job_id: str, body: FailBody) -> None:
        self._call("POST", f"/internal/v1/jobs/{job_id}/fail", body)

    def download(self, signed_path: str, dest: Path, *, sha256: str | None = None) -> Path:
        """Fetch a signed link handed out by claim (a path on this API)."""
        if not signed_path.startswith("/api/v1/assets/"):
            msg = "unexpected download link"
            raise WorkError("BAD_LINK", msg, retryable=False)
        status, content = self.transport("GET", self.base_url.rstrip("/") + signed_path, {}, None)
        if status != 200:
            msg = f"download failed with HTTP {status}"
            raise WorkError("DOWNLOAD_FAILED", msg, retryable=True)
        if sha256 is not None and hashlib.sha256(content).hexdigest() != sha256:
            raise WorkError(
                "INPUT_INTEGRITY",
                "An input file does not match its recorded hash.",
                retryable=False,
            )
        dest.write_bytes(content)
        return dest


@dataclass
class JobContext:
    api: JobApi
    claim: Claim
    workdir: Path
    lease_lost: threading.Event = field(default_factory=threading.Event)

    @property
    def job_id(self) -> str:
        return self.claim.job_id

    @property
    def token(self) -> str:
        return self.claim.lease_token

    def check_lease(self) -> None:
        if self.lease_lost.is_set():
            raise LeaseLostError(self.job_id)


Handler = Callable[[JobContext], CompleteBody]


def _keep_lease(ctx: JobContext, stop: threading.Event) -> None:
    interval = max(1.0, ctx.claim.lease_seconds / 3)
    while not stop.wait(interval):
        try:
            ctx.api.heartbeat(ctx.job_id, ctx.token)
        except ApiError as exc:
            if exc.drop:
                logger.warning("lease lost", extra={"context": {"job_id": ctx.job_id}})
                ctx.lease_lost.set()
                return
            logger.warning("lease heartbeat refused", exc_info=True)
        except Exception:  # transient: the lease outlives a few missed beats
            logger.warning("lease heartbeat failed", exc_info=True)


@dataclass(frozen=True)
class WorkerConfig:
    stage: WorkStage
    worker_id: str
    adapters: tuple[str, ...] = ()


def process(  # noqa: PLR0911 - one return per outcome
    api: JobApi, dispatch: JobDispatch, config: WorkerConfig, handler: Handler
) -> str:
    """Claim and run one dispatched job. Returns what happened (for logs and tests)."""
    if dispatch.stage is not config.stage:
        return "wrong_queue"
    try:
        claim = api.claim(
            dispatch.job_id,
            ClaimRequest(stage=config.stage, worker_id=config.worker_id, adapters=config.adapters),
        )
    except ApiError as exc:
        if exc.drop:
            return f"skipped:{exc.code}"
        raise
    workdir = Path(tempfile.mkdtemp(prefix=f"job-{claim.job_id[:8]}-"))
    ctx = JobContext(api=api, claim=claim, workdir=workdir)
    stop = threading.Event()
    keeper = threading.Thread(target=_keep_lease, args=(ctx, stop), daemon=True)
    keeper.start()
    log = {"job_id": claim.job_id, "attempt": claim.attempt, "stage": claim.stage.value}
    try:
        body = handler(ctx)
        ctx.check_lease()
        api.complete(claim.job_id, body)
        logger.info("job stage completed", extra={"context": log})
        return "completed"
    except (LeaseLostError, ApiError) as exc:
        if isinstance(exc, LeaseLostError) or exc.drop:
            logger.warning("job dropped: lease lost", extra={"context": log})
            return "dropped"
        return _fail(api, ctx, "API_REJECTED", "The control plane refused the result.", True, log)
    except WorkError as exc:
        return _fail(api, ctx, exc.code, exc.message, exc.retryable, log)
    except Exception:
        logger.exception("job stage crashed", extra={"context": log})
        return _fail(api, ctx, "WORKER_ERROR", "The worker hit an unexpected error.", True, log)
    finally:
        stop.set()
        keeper.join(timeout=5)
        shutil.rmtree(workdir, ignore_errors=True)


def _fail(
    api: JobApi, ctx: JobContext, code: str, message: str, retryable: bool, log: dict[str, object]
) -> str:
    try:
        api.fail(
            ctx.job_id,
            FailBody(lease_token=ctx.token, code=code, message=message, retryable=retryable),
        )
    except ApiError as exc:  # lease gone: the sweeper owns the job now
        if not exc.drop:
            logger.warning("fail report refused", exc_info=True)
    logger.warning("job stage failed", extra={"context": {**log, "code": code}})
    return f"failed:{code}"


def run_job_loop(
    client: Redis,
    queues: list[str],
    api: JobApi,
    config: WorkerConfig,
    handler: Handler,
    stop: threading.Event,
    *,
    poll_seconds: int = 2,
) -> None:
    """Pop dispatch hints until stopped. One job at a time per worker process."""
    while not stop.is_set():
        try:
            item = client.brpop(queues, timeout=poll_seconds)
        except Exception:
            logger.warning("queue read failed", exc_info=True)
            stop.wait(poll_seconds)
            continue
        if item is None:
            continue
        _, payload = item
        try:
            dispatch = JobDispatch.model_validate_json(payload)
        except ValueError:
            logger.warning("ignoring malformed dispatch message")
            continue
        try:
            process(api, dispatch, config, handler)
        except Exception:  # API unreachable: the sweeper re-dispatches the job later
            logger.warning("job processing failed", exc_info=True)
