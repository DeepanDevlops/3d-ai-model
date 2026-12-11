"""TRELLIS adapter without a GPU (PB Phase 5 failure modes: GPU unavailable, OOM, corrupt
model output; licence guard; provenance). The real runtime is replaced by a fake."""

from __future__ import annotations

import hashlib
import json
import uuid
from pathlib import Path

import pytest

from image2mesh_common.job_client import JobApi, JobContext, WorkError
from image2mesh_contracts import Claim, InputRef, PrintSettings, WorkStage
from image2mesh_contracts.engines import (
    TRELLIS_CHECKPOINT_REVISION,
    TRELLIS_CODE_REVISION,
    TRELLIS_IMAGE_LARGE,
)
from image2mesh_inference import benchmark
from image2mesh_inference.adapters.base import AdapterFailure, GenerationRequest, InputImage
from image2mesh_inference.adapters.trellis import (
    GpuOutOfMemory,
    GpuUnavailable,
    RuntimeMesh,
    RuntimeResult,
    TrellisImageAdapter,
)
from image2mesh_inference.adapters.trellis_runtime import checkpoint_digest, loaded_forbidden
from image2mesh_inference.jobs import job_seed, make_handler
from image2mesh_inference.registry import AdapterSetupError, build_adapters

TETRA = RuntimeMesh(
    vertices=[(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)],
    faces=[(0, 2, 1), (0, 1, 3), (0, 3, 2), (1, 2, 3)],
)


class FakeRuntime:
    code_revision = TRELLIS_CODE_REVISION
    checkpoint_revision = TRELLIS_CHECKPOINT_REVISION
    checkpoint_sha256: str | None = "c" * 64

    def __init__(self, result: RuntimeResult | Exception) -> None:
        self.result = result
        self.calls: list[tuple[str, int]] = []
        self.steps: list[int | None] = []

    def run(self, image_path: str, seed: int, steps: int | None = None) -> RuntimeResult:
        self.calls.append((image_path, seed))
        self.steps.append(steps)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def _req(n: int = 1, seed: int = 7) -> GenerationRequest:
    imgs = tuple(
        InputImage(view_role=None, sha256="0" * 64, local_path=f"/x{i}.png") for i in range(n)
    )
    return GenerationRequest(images=imgs, seed=seed)


def _adapter(result: RuntimeResult | Exception) -> TrellisImageAdapter:
    return TrellisImageAdapter(FakeRuntime(result))


def test_metadata_is_the_catalogue_entry_and_honest() -> None:
    meta = _adapter(RuntimeResult(TETRA, 1.0)).metadata()
    assert meta == TRELLIS_IMAGE_LARGE.metadata
    assert not meta.is_mock and meta.max_views == 1
    assert meta.commercial_eligibility.value == "pending_legal"
    assert meta.capability_status.value == "experimental"
    assert meta.output_types == ("mesh",)
    assert TRELLIS_IMAGE_LARGE.implemented


def test_success_keeps_raw_mesh_and_records_run() -> None:
    adapter = _adapter(RuntimeResult(TETRA, 11.25))
    mesh = adapter.normalize_output(adapter.generate(_req(seed=99)))
    assert mesh.vertices == tuple(TETRA.vertices) and mesh.faces == tuple(TETRA.faces)
    info = adapter.last_run_info()
    assert info is not None
    assert info.seed == 99 and info.vram_peak_gb == 11.25
    assert info.code_revision == TRELLIS_CODE_REVISION
    assert info.checkpoint_sha256 == "c" * 64


def test_multi_image_is_rejected_not_looped() -> None:
    runtime = FakeRuntime(RuntimeResult(TETRA, 1.0))
    adapter = TrellisImageAdapter(runtime)
    rejection = adapter.validate_capabilities(_req(n=2))
    assert rejection is not None and rejection.code == "TOO_MANY_VIEWS"
    with pytest.raises(AdapterFailure) as exc:
        adapter.generate(_req(n=2))
    assert exc.value.code == "ADAPTER_REJECTED"
    assert runtime.calls == []


@pytest.mark.parametrize(
    ("error", "code", "retryable"),
    [(GpuOutOfMemory(), "GPU_OUT_OF_MEMORY", False), (GpuUnavailable(), "GPU_UNAVAILABLE", True)],
)
def test_gpu_failures_map_to_codes(error: Exception, code: str, retryable: bool) -> None:
    with pytest.raises(AdapterFailure) as exc:
        _adapter(error).generate(_req())
    assert exc.value.code == code and exc.value.retryable is retryable


@pytest.mark.parametrize(
    "mesh",
    [
        RuntimeMesh([], []),
        RuntimeMesh([(0.0, 0.0, float("nan")), (1.0, 0, 0), (0, 1.0, 0)], [(0, 1, 2)]),
        RuntimeMesh([(0.0, 0.0, 0.0), (1.0, 0, 0), (0, 1.0, 0)], [(0, 1, 5)]),
        RuntimeMesh([(0.0, 0.0, 0.0), (1.0, 0, 0), (0, 1.0, 0)], [(0, 1, -1)]),
    ],
)
def test_corrupt_output_is_refused(mesh: RuntimeMesh) -> None:
    adapter = _adapter(RuntimeResult(mesh, 1.0))
    with pytest.raises(AdapterFailure) as exc:
        adapter.normalize_output(adapter.generate(_req()))
    assert exc.value.code == "RAW_OUTPUT_INVALID" and not exc.value.retryable


def test_normalize_refuses_foreign_objects() -> None:
    with pytest.raises(AdapterFailure):
        _adapter(RuntimeResult(TETRA, 1.0)).normalize_output("not a result")


def test_licence_guard_spots_non_commercial_modules() -> None:
    assert loaded_forbidden({"torch": 1, "trellis.pipelines": 1}) == []
    found = loaded_forbidden({"nvdiffrast.torch": 1, "diff_gaussian_rasterization": 1, "x": 1})
    assert found == ["diff_gaussian_rasterization", "nvdiffrast.torch"]


def test_checkpoint_digest_covers_names_and_content(tmp_path: Path) -> None:
    (tmp_path / "ckpts").mkdir()
    (tmp_path / "pipeline.json").write_text("{}")
    (tmp_path / "ckpts" / "a.safetensors").write_bytes(b"abc")
    first = checkpoint_digest(tmp_path)
    assert first == checkpoint_digest(tmp_path)
    (tmp_path / "ckpts" / "a.safetensors").write_bytes(b"abd")
    assert checkpoint_digest(tmp_path) != first


def test_registry_needs_gpu_paths(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TRELLIS_REPO_DIR", raising=False)
    monkeypatch.delenv("TRELLIS_WEIGHTS_DIR", raising=False)
    with pytest.raises(AdapterSetupError):
        build_adapters("development", ["trellis-image-large"])


class FakeApi(JobApi):
    def __init__(self, image: bytes) -> None:
        self.image = image
        self.uploaded: dict[str, bytes] = {}

    def download(self, signed_path: str, dest: Path, *, sha256: str | None = None) -> Path:
        dest.write_bytes(self.image)
        return dest

    def put_artifact(self, job_id: str, lease_token: str, name: str, path: Path) -> None:
        self.uploaded[name] = path.read_bytes()


def _ctx(tmp_path: Path, api: FakeApi, digest: str) -> JobContext:
    claim = Claim(
        job_id=str(uuid.uuid4()),
        stage=WorkStage.INFERENCE,
        attempt=1,
        lease_token="t" * 40,
        lease_seconds=60,
        model_id=TRELLIS_IMAGE_LARGE.model_id,
        settings=PrintSettings(longest_dimension_mm=50),
        inputs=(InputRef(view_role=None, sha256=digest, url="/x"),),
    )
    return JobContext(api=api, claim=claim, workdir=tmp_path)


def test_handler_reports_full_provenance(tmp_path: Path) -> None:
    image = b"png bytes"
    digest = hashlib.sha256(image).hexdigest()
    api = FakeApi(image)
    ctx = _ctx(tmp_path, api, digest)
    runtime = FakeRuntime(RuntimeResult(TETRA, 12.5))
    body = make_handler({TRELLIS_IMAGE_LARGE.model_id: TrellisImageAdapter(runtime)})(ctx)
    prov = body.provenance
    assert prov is not None
    assert prov.model_id == "trellis-image-large" and not prov.is_mock
    assert prov.license_id == "MIT"
    assert prov.code_revision == TRELLIS_CODE_REVISION
    assert prov.checkpoint_revision == TRELLIS_CHECKPOINT_REVISION
    assert prov.checkpoint_sha256 == "c" * 64
    assert prov.vram_peak_gb == 12.5
    assert prov.seed == job_seed(ctx.job_id) == runtime.calls[0][1]
    assert prov.input_sha256 == (digest,)
    assert prov.raw_mesh_sha256 == hashlib.sha256(api.uploaded["raw_mesh"]).hexdigest()
    assert (prov.raw_vertices, prov.raw_faces) == (4, 4)
    assert prov.runtime_seconds is not None and prov.runtime_seconds >= 0


def test_handler_turns_adapter_failure_into_work_error(tmp_path: Path) -> None:
    api = FakeApi(b"img")
    ctx = _ctx(tmp_path, api, hashlib.sha256(b"img").hexdigest())
    handler = make_handler({TRELLIS_IMAGE_LARGE.model_id: _adapter(GpuOutOfMemory())})
    with pytest.raises(WorkError) as exc:
        handler(ctx)
    assert exc.value.code == "GPU_OUT_OF_MEMORY" and not exc.value.retryable
    assert api.uploaded == {}


def test_job_seed_is_stable_per_job() -> None:
    job = str(uuid.uuid4())
    assert job_seed(job) == job_seed(job)
    assert 0 <= job_seed(job) < 2**31


def test_benchmark_runs_repeatably_on_the_mock(tmp_path: Path) -> None:
    image = tmp_path / "a.png"
    image.write_bytes(b"x")
    out = tmp_path / "r.json"
    code = benchmark.main(
        ["--adapter", "mock-cube", "--images", str(image), "--repeats", "2", "--out", str(out)]
    )
    assert code == 0
    report = json.loads(out.read_text())
    assert report["is_mock"] is True and len(report["runs"]) == 2
    assert report["summary"]["a.png"]["identical_output"] is True


def test_steps_reach_the_runtime_and_are_recorded() -> None:
    runtime = FakeRuntime(RuntimeResult(TETRA, 1.0))
    TrellisImageAdapter(runtime).generate(_req())
    adapter = TrellisImageAdapter(runtime, steps=50)
    adapter.generate(_req())
    assert runtime.steps == [None, 50]  # None = checkpoint default, what the app uses
    info = adapter.last_run_info()
    assert info is not None and info.sampler_steps == 50


@pytest.mark.parametrize("steps", [0, 101])
def test_steps_out_of_range_are_refused(steps: int) -> None:
    with pytest.raises(ValueError, match="steps"):
        TrellisImageAdapter(FakeRuntime(RuntimeResult(TETRA, 1.0)), steps=steps)
