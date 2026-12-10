"""Object store keys, path confinement and URL signing (SEC-03), plus cross-view rules."""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest

from image2mesh_api.modules.input_qa import crossview
from image2mesh_api.storage import InvalidKeyError, LocalObjectStore, Signer, check_key
from image2mesh_contracts import Fingerprint, QAIssue, Severity

WS, PROJECT = uuid.uuid4(), uuid.uuid4()
BASE = f"ws/{WS}/projects/{PROJECT}"


@pytest.mark.parametrize(
    "key",
    [
        "../etc/passwd",
        f"{BASE}/../../x",
        f"{BASE}//x",
        "/abs/path",
        f"ws/{WS}/x",
        f"{BASE}/UPPER",
        f"{BASE}/" + "a" * 201,
        "",
    ],
)
def test_rejects_unsafe_keys(key: str) -> None:
    with pytest.raises(InvalidKeyError):
        check_key(key)


def test_store_round_trip_and_cleanup(tmp_path: Path) -> None:
    store = LocalObjectStore(tmp_path / "root")
    src = tmp_path / "src.bin"
    src.write_bytes(b"hello")
    key = f"{BASE}/images/abc/original"
    assert store.put_file(key, src) == 5
    assert store.exists(key)
    assert (store.local_path(key) or Path()).stat().st_mode & 0o777 == 0o600
    with store.open(key) as fh:
        assert fh.read() == b"hello"
    assert list(store.keys(f"ws/{WS}")) == [key]
    store.delete(key)
    store.delete(key)  # idempotent
    assert not store.exists(key)
    assert not (tmp_path / "root" / "ws").exists()  # empty directories removed


def test_signer_binds_purpose_resource_and_expiry() -> None:
    now = [1_000_000]
    signer = Signer(b"k" * 32, clock=lambda: now[0])
    expires, sig = signer.sign("upload", "abc", 60)
    assert signer.verify("upload", "abc", expires, sig) is None
    assert signer.verify("download", "abc", expires, sig) == "SIGNED_URL_INVALID"
    assert signer.verify("upload", "abd", expires, sig) == "SIGNED_URL_INVALID"
    assert signer.verify("upload", "abc", expires + 1, sig) == "SIGNED_URL_INVALID"
    assert Signer(b"j" * 32).verify("upload", "abc", expires, sig) == "SIGNED_URL_INVALID"
    now[0] += 61
    assert signer.verify("upload", "abc", expires, sig) == "SIGNED_URL_EXPIRED"
    with pytest.raises(ValueError, match="32 bytes"):
        Signer(b"short")


def _facts(dhash: str, role: str | None, hue: list[float] | None = None) -> crossview.ImageFacts:
    fp = Fingerprint(
        dhash=dhash, dhash_mirrored=dhash[::-1], hue_histogram=hue or [1.0] + [0.0] * 15
    )
    return crossview.ImageFacts(uuid.uuid4(), role or "image", role, fp, [])


def test_mode_rules_are_blocking() -> None:
    assert {k.issue.code for k in crossview.evaluate([], "single")} == {"NO_IMAGES"}
    one = [_facts("0" * 16, None)]
    assert [k.issue.code for k in crossview.evaluate(one, "multi")] == [
        "MULTI_MODE_NEEDS_TWO_IMAGES",
        "VIEW_ROLE_MISSING",
    ]
    two = [_facts("0" * 16, "front"), _facts("f" * 16, "back")]
    codes = {k.issue.code: k.issue.severity for k in crossview.evaluate(two, "single")}
    assert codes == {"SINGLE_MODE_NEEDS_ONE_IMAGE": Severity.BLOCKING}


def test_pairwise_checks_are_advisory_with_stable_keys() -> None:
    a, b = _facts("0123456789abcdef", "front"), _facts("0123456789abcdee", "back")
    issues = crossview.evaluate([a, b], "multi")
    assert [k.issue.code for k in issues] == ["VIEWS_NEARLY_IDENTICAL"]
    assert issues[0].issue.severity is Severity.ADVISORY
    assert issues[0].key == crossview.evaluate([b, a], "multi")[0].key  # order-independent

    red, blue = [1.0] + [0.0] * 15, [0.0] * 8 + [1.0] + [0.0] * 7
    c, d = _facts("0" * 16, "front", red), _facts("f" * 16, "back", blue)
    assert [k.issue.code for k in crossview.evaluate([c, d], "multi")] == [
        "VIEWS_MAY_SHOW_DIFFERENT_OBJECTS"
    ]
    grey = [0.0] * 16  # no colour information: no opinion
    e = _facts("f" * 16, "back", grey)
    assert crossview.evaluate([c, e], "multi") == []


def test_image_issues_keep_their_severity() -> None:
    blank = QAIssue(code="IMAGE_BLANK", severity=Severity.BLOCKING, message="m", action="a.")
    facts = _facts("0" * 16, None)
    facts = crossview.ImageFacts(facts.id, "x", None, facts.fingerprint, [blank])
    (keyed,) = crossview.evaluate([facts], "single")
    assert keyed.key == f"{facts.id}:IMAGE_BLANK" and not keyed.issue.overridable
