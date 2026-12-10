"""Preflight behaviour on the synthetic fixtures (PB Phase 3 verification list)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from image2mesh_imaging.analyze import NORMALIZED_FILE, THUMBNAIL_FILE, Limits, process
from image2mesh_imaging.formats import sniff
from PIL import Image

from image2mesh_contracts import ImageAnalysis, ImageRejection, Severity

FIXTURES = Path(__file__).resolve().parents[3] / "tests" / "fixtures" / "images"
QUIET = {"SUBJECT_CLASS_UNKNOWN"}  # always present, by design (IN-06)


def run(name: str, tmp_path: Path, limits: Limits | None = None) -> ImageAnalysis | ImageRejection:
    return process(FIXTURES / name, tmp_path / "out", limits or Limits())


def codes(result: ImageAnalysis | ImageRejection) -> set[str]:
    assert isinstance(result, ImageAnalysis), result
    return {i.code for i in result.issues} - QUIET


@pytest.mark.parametrize(
    "name",
    ["good_front.jpg", "good_back.jpg", "good_left.jpg", "good_right.jpg", "good_front.webp"],
)
def test_good_images_have_no_findings(name: str, tmp_path: Path) -> None:
    result = run(name, tmp_path)
    assert codes(result) == set()
    assert isinstance(result, ImageAnalysis)
    assert (tmp_path / "out" / NORMALIZED_FILE).exists()
    assert (tmp_path / "out" / THUMBNAIL_FILE).exists()


@pytest.mark.parametrize(
    ("name", "expected", "severity"),
    [
        ("low_res.jpg", "LOW_RESOLUTION", Severity.ADVISORY),
        ("blurry.jpg", "IMAGE_BLURRY", Severity.ADVISORY),
        ("dark.jpg", "UNDEREXPOSED", Severity.ADVISORY),
        ("small_subject.jpg", "SUBJECT_TOO_SMALL", Severity.ADVISORY),
        ("cropped.jpg", "SUBJECT_CROPPED", Severity.ADVISORY),
        ("busy_background.jpg", "BACKGROUND_COMPLEX", Severity.ADVISORY),
        ("blank.png", "IMAGE_BLANK", Severity.BLOCKING),
        ("rotated_exif.jpg", "ORIENTATION_CORRECTED", Severity.INFO),
        ("transparent.png", "TRANSPARENT_BACKGROUND", Severity.INFO),
    ],
)
def test_quality_findings(name: str, expected: str, severity: Severity, tmp_path: Path) -> None:
    result = run(name, tmp_path)
    assert codes(result) == {expected}, codes(result)
    assert isinstance(result, ImageAnalysis)
    issue = next(i for i in result.issues if i.code == expected)
    assert issue.severity is severity
    assert issue.overridable is (severity is Severity.ADVISORY)


@pytest.mark.parametrize(
    ("name", "code"),
    [
        ("corrupt_truncated.jpg", "CORRUPT_IMAGE"),
        ("not_an_image.jpg", "UNSUPPORTED_FORMAT"),
        ("fake_heic.heic", "UNSUPPORTED_FORMAT"),
        ("bomb.png", "IMAGE_TOO_MANY_PIXELS"),
        ("tiny.png", "IMAGE_TOO_SMALL"),
        ("animated.webp", "ANIMATED_IMAGE_UNSUPPORTED"),
    ],
)
def test_rejections(name: str, code: str, tmp_path: Path) -> None:
    result = run(name, tmp_path)
    assert isinstance(result, ImageRejection)
    assert result.code == code
    assert result.action and result.message
    assert not (tmp_path / "out" / NORMALIZED_FILE).exists()  # nothing derived is kept


def test_heic_gets_a_specific_hint(tmp_path: Path) -> None:
    result = run("fake_heic.heic", tmp_path)
    assert isinstance(result, ImageRejection) and "HEIC" in result.message


def test_oversized_file_is_rejected_before_decoding(tmp_path: Path) -> None:
    result = run("good_front.jpg", tmp_path, Limits(max_bytes=10_000))
    assert isinstance(result, ImageRejection) and result.code == "FILE_TOO_LARGE"


def test_rotation_is_applied_and_metadata_stripped(tmp_path: Path) -> None:
    result = run("rotated_exif.jpg", tmp_path)
    assert isinstance(result, ImageAnalysis)
    assert (result.metrics.width, result.metrics.height) == (1024, 768)  # upright again
    assert result.metrics.exif_orientation == 6
    with Image.open(tmp_path / "out" / NORMALIZED_FILE) as normalized:
        assert normalized.size == (1024, 768)
        assert not normalized.getexif()  # no EXIF (orientation, GPS, camera) in derived files
        assert "icc_profile" not in normalized.info


def test_mirror_fingerprint_matches_mirrored_copy(tmp_path: Path) -> None:
    front = run("good_front.jpg", tmp_path / "a")
    mirrored = run("mirrored_front.jpg", tmp_path / "b")
    assert isinstance(front, ImageAnalysis) and isinstance(mirrored, ImageAnalysis)
    distance = bin(
        int(front.fingerprint.dhash_mirrored, 16) ^ int(mirrored.fingerprint.dhash, 16)
    ).count("1")
    assert distance <= 4


def test_subject_is_unknown_without_a_classifier(tmp_path: Path) -> None:
    result = run("good_front.jpg", tmp_path)
    assert isinstance(result, ImageAnalysis)
    assert result.subject.category.value == "UNKNOWN"
    assert result.subject.confidence is None


def test_every_finding_is_actionable(tmp_path: Path) -> None:
    for f in sorted(FIXTURES.iterdir()):
        if f.suffix == ".py":
            continue
        result = process(f, tmp_path / f.stem, Limits())
        issues = result.issues if isinstance(result, ImageAnalysis) else [result]
        for issue in issues:
            assert len(issue.action) > 10 and issue.action.rstrip().endswith("."), (f.name, issue)


def test_sniff_ignores_file_names() -> None:
    assert sniff((FIXTURES / "not_an_image.jpg").read_bytes()[:16]) is None
    assert sniff((FIXTURES / "good_front.webp").read_bytes()[:16]) == "WEBP"


def test_sandbox_subprocess_contract(tmp_path: Path) -> None:
    """Runs exactly as the API does: isolated mode, empty environment."""

    def sandbox(name: str) -> tuple[int, dict[str, object]]:
        proc = subprocess.run(  # noqa: S603 - fixed argv, no shell
            [
                sys.executable,
                "-I",
                "-m",
                "image2mesh_imaging.sandbox",
                "--input",
                str(FIXTURES / name),
                "--output-dir",
                str(tmp_path / name),
            ],
            capture_output=True,
            timeout=60,
            env={},
            check=False,
        )
        return proc.returncode, json.loads(proc.stdout or b"{}")

    code, body = sandbox("good_front.jpg")
    assert code == 0 and body["status"] == "accepted"
    code, body = sandbox("bomb.png")
    assert code == 0 and body["status"] == "rejected" and body["code"] == "IMAGE_TOO_MANY_PIXELS"
