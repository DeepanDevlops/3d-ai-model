"""Identify an image format from its first bytes. File names and declared types are ignored."""

from __future__ import annotations

from typing import Literal

SupportedFormat = Literal["JPEG", "PNG", "WEBP"]
SUPPORTED_CONTENT_TYPES: dict[str, SupportedFormat] = {
    "image/jpeg": "JPEG",
    "image/png": "PNG",
    "image/webp": "WEBP",
}
HEADER_BYTES = 16


def sniff(head: bytes) -> SupportedFormat | None:
    if head.startswith(b"\xff\xd8\xff"):
        return "JPEG"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "PNG"
    if len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "WEBP"
    return None


def looks_like_heic(head: bytes) -> bool:
    """HEIC/HEIF/AVIF use an ISO-BMFF 'ftyp' box. Recognised only to give a helpful message."""
    return (
        len(head) >= 12
        and head[4:8] == b"ftyp"
        and head[8:12]
        in {
            b"heic",
            b"heix",
            b"hevc",
            b"mif1",
            b"msf1",
            b"avif",
        }
    )
