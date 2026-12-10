from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from image2mesh_contracts import (
    AdapterMetadata,
    CapabilityStatus,
    CommercialEligibility,
    ErrorBody,
    InputMode,
    WorkerHeartbeat,
    WorkerKind,
)
from image2mesh_contracts.worker import heartbeat_key


def _meta(**overrides: object) -> AdapterMetadata:
    base: dict[str, object] = {
        "model_id": "mock-cube",
        "version": "1",
        "is_mock": True,
        "input_modes": (InputMode.SINGLE_IMAGE,),
        "max_views": 1,
        "capability_status": CapabilityStatus.VERIFIED,
        "license_id": "internal-test",
        "commercial_eligibility": CommercialEligibility.NOT_APPLICABLE,
        "min_vram_gb": 0,
        "output_types": ("mesh",),
    }
    base.update(overrides)
    return AdapterMetadata.model_validate(base)


def test_valid_mock_metadata() -> None:
    assert _meta().is_mock


def test_mock_flag_must_match_prefix() -> None:
    with pytest.raises(ValidationError, match="mock-"):
        _meta(model_id="trellis-image-large")
    with pytest.raises(ValidationError, match="mock-"):
        _meta(model_id="mock-x", is_mock=False, commercial_eligibility="approved")


def test_mock_cannot_claim_commercial_approval() -> None:
    with pytest.raises(ValidationError, match="not_applicable"):
        _meta(commercial_eligibility=CommercialEligibility.APPROVED)


def test_single_view_adapter_cannot_claim_several_views() -> None:
    with pytest.raises(ValidationError, match="max_views=1"):
        _meta(max_views=4)


def test_multi_view_adapter_may_declare_several_views() -> None:
    assert _meta(input_modes=(InputMode.MULTI_VIEW,), max_views=4).max_views == 4


def test_error_code_must_be_stable_upper_snake() -> None:
    ErrorBody(code="NOT_FOUND", message="x")
    with pytest.raises(ValidationError):
        ErrorBody(code="not found", message="x")


def test_heartbeat_roundtrip_and_key() -> None:
    now = datetime.now(timezone.utc)
    hb = WorkerHeartbeat(
        worker_id="w1", kind=WorkerKind.GEOMETRY, version="0.1.0", started_at=now, sent_at=now
    )
    assert WorkerHeartbeat.model_validate_json(hb.model_dump_json()) == hb
    assert heartbeat_key(WorkerKind.GEOMETRY, "w1") == "image2mesh:worker:geometry:w1"
