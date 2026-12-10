"""Decode, normalise and measure one untrusted image.

Order matters for safety: size limit -> magic bytes -> header-only dimensions (pixel limit,
decompression-bomb guard) -> frame count -> full decode. Nothing is decoded before the cheap
checks pass.

Thresholds are initial values tuned on synthetic fixtures only. They must be recalibrated
against the real benchmark set (BEN-01) before they are trusted; see docs/INPUT_GUIDE.md.
"""

from __future__ import annotations

import io
import warnings
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from numpy.typing import NDArray
from PIL import Image, ImageCms, ImageOps, UnidentifiedImageError

from image2mesh_contracts import (
    Fingerprint,
    ImageAnalysis,
    ImageMetrics,
    ImageRejection,
    QAIssue,
    Severity,
)
from image2mesh_imaging.formats import HEADER_BYTES, SupportedFormat, looks_like_heic, sniff
from image2mesh_imaging.subject import NoSubjectAnalyzer, SubjectAnalyzer

Float = NDArray[np.float32]
Mask = NDArray[np.bool_]


@dataclass(frozen=True)
class Limits:
    max_bytes: int = 20 * 1024 * 1024
    max_pixels: int = 40_000_000
    min_short_side: int = 256
    normalized_max_side: int = 4096
    thumbnail_side: int = 512


# Initial thresholds (synthetic calibration; see module docstring).
LOW_RES_SHORT_SIDE = 768
BLUR_SHARPNESS = 0.05
DARK_MEAN = 55.0
BRIGHT_MEAN = 225.0
CLIP_FRACTION = 0.5
BLANK_STD = 3.0
BACKGROUND_SPREAD_COMPLEX = 45.0
SUBJECT_MIN_OCCUPANCY = 0.08
ANALYSIS_SIDE = 512

NORMALIZED_FILE = "normalized.png"
THUMBNAIL_FILE = "thumbnail.webp"


def _reject(code: str, message: str, action: str) -> ImageRejection:
    return ImageRejection(code=code, message=message, action=action)


def _issue(
    code: str,
    severity: Severity,
    message: str,
    action: str,
    **metric: float | int | str | None,
) -> QAIssue:
    return QAIssue(code=code, severity=severity, message=message, action=action, metric=metric)


UNSUPPORTED_ACTION = "Save or export the photo as JPEG, PNG or WebP and upload it again."


def process(
    path: Path,
    out_dir: Path,
    limits: Limits,
    analyzer: SubjectAnalyzer | None = None,
) -> ImageAnalysis | ImageRejection:
    size = path.stat().st_size
    if size > limits.max_bytes:
        return _reject(
            "FILE_TOO_LARGE",
            f"The file is {size / 1_048_576:.1f} MB; the limit is "
            f"{limits.max_bytes / 1_048_576:.0f} MB.",
            "Export the photo at a lower quality or resolution and upload it again.",
        )
    with path.open("rb") as fh:
        head = fh.read(HEADER_BYTES)
    fmt = sniff(head)
    if fmt is None:
        if looks_like_heic(head):
            return _reject(
                "UNSUPPORTED_FORMAT",
                "HEIC/HEIF/AVIF photos are not supported yet.",
                "On iPhone use Settings > Camera > Formats > Most Compatible, or export as JPEG.",
            )
        return _reject(
            "UNSUPPORTED_FORMAT", "This file is not a JPEG, PNG or WebP image.", UNSUPPORTED_ACTION
        )

    decoded = _decode(path, fmt, limits)
    if isinstance(decoded, ImageRejection):
        return decoded
    image, orientation, icc = decoded

    short = min(image.size)
    if short < limits.min_short_side:
        return _reject(
            "IMAGE_TOO_SMALL",
            f"The image is {image.width}x{image.height} px; at least "
            f"{limits.min_short_side} px on the short side is required.",
            "Upload a higher-resolution photo (ideally 1024 px or more on the short side).",
        )

    issues: list[QAIssue] = []
    image, profile_issue = _to_srgb(image, icc)
    if profile_issue:
        issues.append(profile_issue)
    has_alpha = image.mode in {"RGBA", "LA", "PA"} or "transparency" in image.info
    image = image.convert("RGBA" if has_alpha else "RGB")

    if orientation not in (None, 1):
        issues.append(
            _issue(
                "ORIENTATION_CORRECTED",
                Severity.INFO,
                "The photo was rotated using its camera orientation tag.",
                "Check the thumbnail is upright; no action is needed if it is.",
                exif_orientation=orientation,
            )
        )

    normalized = image
    if max(image.size) > limits.normalized_max_side:
        normalized = ImageOps.contain(
            image,
            (limits.normalized_max_side, limits.normalized_max_side),
            Image.Resampling.LANCZOS,
        )
        issues.append(
            _issue(
                "IMAGE_DOWNSCALED",
                Severity.INFO,
                f"A working copy was scaled down to {limits.normalized_max_side} px; "
                "your original is kept unchanged.",
                "No action needed.",
            )
        )
    out_dir.mkdir(parents=True, exist_ok=True)
    # Saved without EXIF/XMP/ICC: location and camera metadata never leave the original.
    normalized.save(out_dir / NORMALIZED_FILE, format="PNG")
    thumb = ImageOps.contain(
        image, (limits.thumbnail_side, limits.thumbnail_side), Image.Resampling.LANCZOS
    )
    thumb.save(out_dir / THUMBNAIL_FILE, format="WEBP", quality=82)

    metrics, fingerprint = _measure(image, fmt, orientation)
    issues.extend(_quality_issues(metrics, short))
    subject = (analyzer or NoSubjectAnalyzer()).analyze(image)
    issues.append(
        _issue(
            "SUBJECT_CLASS_UNKNOWN",
            Severity.INFO,
            "The type of object was not identified (no classifier is installed).",
            "No action needed; this does not block generation.",
        )
    )
    return ImageAnalysis(
        metrics=metrics,
        fingerprint=fingerprint,
        subject=subject,
        issues=issues,
        normalized_file=NORMALIZED_FILE,
        thumbnail_file=THUMBNAIL_FILE,
    )


def _decode(
    path: Path, fmt: SupportedFormat, limits: Limits
) -> tuple[Image.Image, int | None, object] | ImageRejection:
    """Header checks first, then a full decode. Returns (oriented image, orientation, icc)."""
    width = height = 0
    Image.MAX_IMAGE_PIXELS = limits.max_pixels
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        try:
            with Image.open(path, formats=[fmt]) as opened:
                width, height = opened.size
                if width * height > limits.max_pixels:
                    return _too_many_pixels(width, height, limits)
                if getattr(opened, "n_frames", 1) > 1:
                    return _reject(
                        "ANIMATED_IMAGE_UNSUPPORTED",
                        "Animated images are not supported.",
                        "Upload a single still photo of the subject.",
                    )
                orientation = _exif_orientation(opened)
                opened.load()
                icc = opened.info.get("icc_profile")
                return ImageOps.exif_transpose(opened), orientation, icc
        except (Image.DecompressionBombError, Image.DecompressionBombWarning):
            return _too_many_pixels(width, height, limits)
        except (UnidentifiedImageError, OSError, SyntaxError, ValueError, EOFError):
            return _reject(
                "CORRUPT_IMAGE",
                "The file is damaged or incomplete and cannot be read as an image.",
                "Upload the original photo again; if it fails, re-export it from your photo app.",
            )


def _too_many_pixels(width: int, height: int, limits: Limits) -> ImageRejection:
    return _reject(
        "IMAGE_TOO_MANY_PIXELS",
        f"The image is {width}x{height} px ({width * height / 1e6:.0f} MP); the limit is "
        f"{limits.max_pixels / 1e6:.0f} MP.",
        "Resize the photo (for example to 4000 px on the long side) and upload it again.",
    )


def _exif_orientation(image: Image.Image) -> int | None:
    try:
        value = image.getexif().get(0x0112)
    except (OSError, ValueError, SyntaxError):
        return None
    return value if isinstance(value, int) and 1 <= value <= 8 else None


def _to_srgb(image: Image.Image, icc: object) -> tuple[Image.Image, QAIssue | None]:
    if not isinstance(icc, bytes) or not icc:
        return image, None
    try:
        src = ImageCms.ImageCmsProfile(io.BytesIO(icc))
        dst = ImageCms.createProfile("sRGB")
        mode = "RGBA" if image.mode in {"RGBA", "LA", "PA"} else "RGB"
        converted = ImageCms.profileToProfile(image.convert(mode), src, dst, outputMode=mode)
    except (ImageCms.PyCMSError, OSError, ValueError, TypeError):
        return image, _issue(
            "COLOR_PROFILE_IGNORED",
            Severity.INFO,
            "The embedded colour profile could not be applied; colours may look slightly off.",
            "No action needed for shape reconstruction.",
        )
    if not isinstance(converted, Image.Image):  # pragma: no cover - inPlace=False returns an image
        return image, None
    return converted, None


# --------------------------------------------------------------------------- measurements


def _measure(
    image: Image.Image, fmt: SupportedFormat, orientation: int | None
) -> tuple[ImageMetrics, Fingerprint]:
    work = ImageOps.contain(image, (ANALYSIS_SIDE, ANALYSIS_SIDE), Image.Resampling.BOX)
    rgb = np.asarray(work.convert("RGB"), dtype=np.float32)
    gray = np.asarray(work.convert("L"), dtype=np.float32)
    alpha = np.asarray(work.getchannel("A"), dtype=np.float32) if work.mode == "RGBA" else None

    transparent_fraction = float(np.mean(alpha < 16)) if alpha is not None else 0.0
    mask, background, occupancy, touches = _subject_mask(rgb, alpha, transparent_fraction)
    region = gray[mask] if mask is not None and mask.any() else gray.ravel()

    metrics = ImageMetrics(
        width=image.width,
        height=image.height,
        source_format=fmt,
        exif_orientation=orientation,
        has_alpha=alpha is not None,
        transparent_fraction=round(transparent_fraction, 4),
        sharpness=round(_sharpness(_subject_crop(gray, mask)), 4),
        mean_luminance=round(float(region.mean()), 2),
        dark_fraction=round(float(np.mean(region < 20)), 4),
        bright_fraction=round(float(np.mean(region > 240)), 4),
        luminance_std=round(float(gray.std()), 2),
        background=background,
        subject_occupancy=None if occupancy is None else round(occupancy, 4),
        subject_touches_edge=touches,
    )
    fingerprint = Fingerprint(
        dhash=_dhash(work),
        dhash_mirrored=_dhash(ImageOps.mirror(work)),
        hue_histogram=_hue_histogram(work, mask),
    )
    return metrics, fingerprint


def _subject_crop(gray: Float, mask: Mask | None) -> Float:
    """The subject's bounding box (plus a margin) when known, else the whole frame."""
    if mask is None or not mask.any():
        return gray
    rows = np.flatnonzero(mask.any(axis=1))
    cols = np.flatnonzero(mask.any(axis=0))
    pad = 4
    return gray[
        max(0, rows[0] - pad) : rows[-1] + pad + 1,
        max(0, cols[0] - pad) : cols[-1] + pad + 1,
    ]


def _sharpness(gray: Float) -> float:
    """Laplacian variance divided by intensity variance.

    Plain Laplacian variance also falls with low contrast (dark photos) and with small
    subjects; normalising by the region's own variance measures focus rather than contrast.
    """
    if gray.shape[0] < 3 or gray.shape[1] < 3:
        return 0.0
    lap = gray[1:-1, 2:] + gray[1:-1, :-2] + gray[2:, 1:-1] + gray[:-2, 1:-1] - 4 * gray[1:-1, 1:-1]
    return float(lap.var() / max(float(gray.var()), 1.0))


def _subject_mask(
    rgb: Float, alpha: Float | None, transparent_fraction: float
) -> tuple[Mask | None, str, float | None, bool | None]:
    """Rough subject/background split without any model.

    - Transparent background: the alpha channel is the mask.
    - Plain background: pixels far from the typical border colour are "subject".
    - Busy background: no estimate (occupancy None) rather than a guess.
    """
    h, w = rgb.shape[:2]
    if alpha is not None and transparent_fraction > 0.02:
        mask = alpha >= 128
        background = "transparent"
    else:
        band = max(2, round(0.03 * min(h, w)))
        border = np.concatenate(
            [
                rgb[:band].reshape(-1, 3),
                rgb[-band:].reshape(-1, 3),
                rgb[:, :band].reshape(-1, 3),
                rgb[:, -band:].reshape(-1, 3),
            ]
        )
        reference = np.median(border, axis=0)
        # 70th percentile tolerates one side of the frame being covered by the subject.
        spread = float(np.percentile(np.linalg.norm(border - reference, axis=1), 70))
        if spread > BACKGROUND_SPREAD_COMPLEX:
            return None, "complex", None, None
        distance = np.linalg.norm(rgb - reference, axis=2)
        mask = distance > max(30.0, 2 * spread + 10)
        background = "plain"
    if not mask.any():
        return mask, background, 0.0, False
    rows = np.flatnonzero(mask.any(axis=1))
    cols = np.flatnonzero(mask.any(axis=0))
    occupancy = ((rows[-1] - rows[0] + 1) * (cols[-1] - cols[0] + 1)) / (h * w)
    edge = max(1, round(0.01 * min(h, w)))
    touches = bool(
        mask[:edge].mean() > 0.02
        or mask[-edge:].mean() > 0.02
        or mask[:, :edge].mean() > 0.02
        or mask[:, -edge:].mean() > 0.02
    )
    return mask, background, float(occupancy), touches


def _dhash(image: Image.Image) -> str:
    small = np.asarray(image.convert("L").resize((9, 8), Image.Resampling.BOX), dtype=np.int16)
    bits = (small[:, 1:] > small[:, :-1]).ravel()
    value = 0
    for bit in bits:
        value = (value << 1) | int(bit)
    return f"{value:016x}"


def _hue_histogram(image: Image.Image, mask: Mask | None) -> list[float]:
    hsv = np.asarray(image.convert("RGB").convert("HSV"), dtype=np.float32)
    hue, sat, val = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    chromatic = (sat > 40) & (val > 40)
    if mask is not None and mask.shape == chromatic.shape:
        chromatic &= mask
    values = hue[chromatic]
    if values.size == 0:
        return [0.0] * 16
    hist, _ = np.histogram(values, bins=16, range=(0, 256))
    total = float(hist.sum())
    return [round(float(v) / total, 4) for v in hist]


# --------------------------------------------------------------------------- issues


def _quality_issues(m: ImageMetrics, short_side: int) -> list[QAIssue]:
    issues: list[QAIssue] = []
    if m.luminance_std < BLANK_STD or m.transparent_fraction > 0.995:
        issues.append(
            _issue(
                "IMAGE_BLANK",
                Severity.BLOCKING,
                "The image is almost a single flat colour; no subject is visible.",
                "Replace it with a photo that clearly shows the object.",
                luminance_std=m.luminance_std,
            )
        )
        return issues  # other measurements are meaningless for a blank frame
    if short_side < LOW_RES_SHORT_SIDE:
        issues.append(
            _issue(
                "LOW_RESOLUTION",
                Severity.ADVISORY,
                f"The image is only {m.width}x{m.height} px, so fine detail may be lost.",
                "Use a photo with at least 1024 px on the short side if you have one.",
                short_side=short_side,
            )
        )
    if m.sharpness < BLUR_SHARPNESS:
        issues.append(
            _issue(
                "IMAGE_BLURRY",
                Severity.ADVISORY,
                "The image looks blurred or out of focus; edges and thin parts may be wrong.",
                "Retake the photo with the subject in focus, steady camera and good light.",
                sharpness=m.sharpness,
            )
        )
    if m.mean_luminance < DARK_MEAN or m.dark_fraction > CLIP_FRACTION:
        issues.append(
            _issue(
                "UNDEREXPOSED",
                Severity.ADVISORY,
                "The subject is very dark; shape detail in shadows may be lost.",
                "Retake the photo with more even light, or brighten it before uploading.",
                mean_luminance=m.mean_luminance,
            )
        )
    elif m.mean_luminance > BRIGHT_MEAN or m.bright_fraction > CLIP_FRACTION:
        issues.append(
            _issue(
                "OVEREXPOSED",
                Severity.ADVISORY,
                "The subject is very bright or washed out; surface detail may be lost.",
                "Retake the photo with less direct light or lower exposure.",
                mean_luminance=m.mean_luminance,
            )
        )
    if m.background == "complex":
        issues.append(
            _issue(
                "BACKGROUND_COMPLEX",
                Severity.ADVISORY,
                "The background is busy, so the subject could not be separated reliably.",
                "Photograph the object against a plain, contrasting background.",
            )
        )
    if m.background == "transparent":
        issues.append(
            _issue(
                "TRANSPARENT_BACKGROUND",
                Severity.INFO,
                "The background is transparent; visible pixels are treated as the subject.",
                "No action needed.",
                transparent_fraction=m.transparent_fraction,
            )
        )
    if m.subject_occupancy is not None and m.subject_occupancy < SUBJECT_MIN_OCCUPANCY:
        issues.append(
            _issue(
                "SUBJECT_TOO_SMALL",
                Severity.ADVISORY,
                "The subject fills only a small part of the frame.",
                "Move closer or crop so the object fills most of the photo, with a small margin.",
                subject_occupancy=m.subject_occupancy,
            )
        )
    if m.subject_touches_edge:
        issues.append(
            _issue(
                "SUBJECT_CROPPED",
                Severity.ADVISORY,
                "The subject appears to touch or run past the edge of the photo.",
                "Retake the photo with the whole object visible and a small margin around it.",
            )
        )
    return issues
