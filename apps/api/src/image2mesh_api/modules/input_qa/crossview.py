"""Checks across a project's images (IN-04, IN-07) and mode rules (IN-03, D-04).

Pure functions over the stored analyses, so they are cheap to recompute on every read.
The similarity heuristics are deliberately conservative and only ever *advisory*: they
compare 64-bit difference hashes and coarse hue histograms, which cannot prove two photos
show the same or different objects. Thresholds were set on synthetic fixtures only (see
docs/INPUT_GUIDE.md) and must be recalibrated on the benchmark set.
"""

from __future__ import annotations

import itertools
import uuid
from dataclasses import dataclass
from typing import Any

from image2mesh_contracts import Fingerprint, QAIssue, Severity

NEAR_DUPLICATE_MAX_DISTANCE = 2
MIRROR_MAX_DISTANCE = 1
MIRROR_MIN_DIRECT_DISTANCE = 3
HUE_MISMATCH_L1 = 1.2
MAX_IMAGES = 4


@dataclass(frozen=True)
class ImageFacts:
    id: uuid.UUID
    label: str  # e.g. "front" or "image 2", used in messages
    view_role: str | None
    fingerprint: Fingerprint
    issues: list[QAIssue]


@dataclass(frozen=True)
class KeyedIssue:
    key: str
    image_ids: tuple[uuid.UUID, ...]
    issue: QAIssue


def facts_from_analysis(
    image_id: uuid.UUID, label: str, view_role: str | None, analysis: dict[str, Any]
) -> ImageFacts:
    return ImageFacts(
        id=image_id,
        label=label,
        view_role=view_role,
        fingerprint=Fingerprint.model_validate(analysis["fingerprint"]),
        issues=[QAIssue.model_validate(i) for i in analysis["issues"]],
    )


def _hamming(a: str, b: str) -> int:
    return (int(a, 16) ^ int(b, 16)).bit_count()


def _hue_l1(a: list[float], b: list[float]) -> float | None:
    if sum(a) == 0 or sum(b) == 0:
        return None  # no colour information (grey or very dark): no opinion
    return sum(abs(x - y) for x, y in zip(a, b, strict=True))


def _pair_key(code: str, a: ImageFacts, b: ImageFacts) -> str:
    first, second = sorted([str(a.id), str(b.id)])
    return f"set:{code}:{first}:{second}"


def _pair_issues(a: ImageFacts, b: ImageFacts) -> list[KeyedIssue]:
    out: list[KeyedIssue] = []
    fa, fb = a.fingerprint, b.fingerprint
    direct = _hamming(fa.dhash, fb.dhash)
    mirrored = min(_hamming(fa.dhash_mirrored, fb.dhash), _hamming(fb.dhash_mirrored, fa.dhash))

    def add(code: str, message: str, action: str, **metric: float | int | None) -> None:
        issue = QAIssue(
            code=code, severity=Severity.ADVISORY, message=message, action=action, metric=metric
        )
        out.append(KeyedIssue(_pair_key(code, a, b), (a.id, b.id), issue))

    if direct <= NEAR_DUPLICATE_MAX_DISTANCE:
        add(
            "VIEWS_NEARLY_IDENTICAL",
            f"{a.label} and {b.label} look almost the same, so the second adds little information.",
            "Replace one of them with a photo taken from a different side.",
            hash_distance=direct,
        )
    elif mirrored <= MIRROR_MAX_DISTANCE and direct >= MIRROR_MIN_DIRECT_DISTANCE:
        add(
            "POSSIBLY_MIRRORED",
            f"{b.label} looks like a mirror image of {a.label}. Mirrored photos (for example "
            "from a selfie camera) give wrong left/right geometry.",
            "If either photo was flipped, retake it without mirroring. If the object is simply "
            "symmetric, acknowledge this warning.",
            mirrored_hash_distance=mirrored,
        )
    hue = _hue_l1(fa.hue_histogram, fb.hue_histogram)
    if hue is not None and hue >= HUE_MISMATCH_L1:
        add(
            "VIEWS_MAY_SHOW_DIFFERENT_OBJECTS",
            f"The colours of {a.label} and {b.label} differ strongly; they may show different "
            "objects (low-confidence check).",
            "Make sure every photo shows the same object. If they do (e.g. very different "
            "lighting), acknowledge this warning.",
            hue_distance=round(hue, 3),
        )
    return out


def evaluate(images: list[ImageFacts], mode: str) -> list[KeyedIssue]:
    """Every issue that currently applies to the input set, each with a stable key."""
    issues: list[KeyedIssue] = []
    for image in images:
        for issue in image.issues:
            issues.append(KeyedIssue(f"{image.id}:{issue.code}", (image.id,), issue))

    def set_issue(code: str, message: str, action: str) -> None:
        issue = QAIssue(code=code, severity=Severity.BLOCKING, message=message, action=action)
        issues.append(KeyedIssue(f"set:{code}", (), issue))

    count = len(images)
    if count == 0:
        set_issue("NO_IMAGES", "No images have been added yet.", "Upload at least one photo.")
        return issues
    if mode == "single" and count != 1:
        set_issue(
            "SINGLE_MODE_NEEDS_ONE_IMAGE",
            f"Single-image mode uses exactly one photo, but {count} are added.",
            "Remove the extra photos, or switch to multi-view mode.",
        )
    if mode == "multi":
        if count < 2:
            set_issue(
                "MULTI_MODE_NEEDS_TWO_IMAGES",
                "Multi-view mode needs 2 to 4 photos of the same object.",
                "Add photos from other sides, or switch to single-image mode.",
            )
        for image in images:
            if image.view_role is None:
                issue = QAIssue(
                    code="VIEW_ROLE_MISSING",
                    severity=Severity.BLOCKING,
                    message=f"{image.label} has no view label. Upload order is never used to "
                    "guess which side a photo shows.",
                    action="Choose front, back, left, right, top or bottom for this photo.",
                )
                issues.append(KeyedIssue(f"{image.id}:VIEW_ROLE_MISSING", (image.id,), issue))
    for a, b in itertools.combinations(images, 2):
        issues.extend(_pair_issues(a, b))
    return issues
