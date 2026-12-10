"""Regenerate the synthetic image fixtures (deterministic). All images are drawn here; none
is a photo of a person or a customer image.

    .venv/bin/python tests/fixtures/images/generate.py

Each fixture targets one preflight behaviour; tests/fixtures/images/README.md lists them.
"""

from __future__ import annotations

import io
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

OUT = Path(__file__).resolve().parent
W, H = 1024, 768
BACKGROUND = (232, 230, 226)
ORANGE = (214, 120, 40)
BLUE = (40, 90, 200)


def _object(
    size: tuple[int, int] = (W, H),
    color: tuple[int, int, int] = ORANGE,
    box: tuple[float, float, float, float] = (0.3, 0.2, 0.7, 0.85),
    seed: int = 1,
    shape: str = "body",
    arm: float | None = 1.0,
    background: tuple[int, int, int] | None = BACKGROUND,
) -> Image.Image:
    """A textured 'figurine' (body + head) so blur and edge metrics have something to measure."""
    w, h = size
    rng = np.random.default_rng(seed)
    if background is None:
        canvas = Image.new("RGBA", size, (0, 0, 0, 0))
    else:
        canvas = Image.new("RGB", size, background)
    mask = Image.new("L", size, 0)
    draw = ImageDraw.Draw(mask)
    x0, y0, x1, y1 = box[0] * w, box[1] * h, box[2] * w, box[3] * h
    if shape == "body":
        draw.rounded_rectangle((x0, y0 + (y1 - y0) * 0.3, x1, y1), radius=int(w * 0.03), fill=255)
        cx, r = (x0 + x1) / 2, (x1 - x0) * 0.3
        draw.ellipse((cx - r, y0, cx + r, y0 + 2 * r), fill=255)
        if arm is not None:  # asymmetric feature: -1 = left side, +1 = right side
            ax = x1 if arm > 0 else x0 - (x1 - x0) * 0.35
            ay = y0 + (y1 - y0) * (0.35 + 0.1 * abs(arm))
            draw.rectangle((ax, ay, ax + (x1 - x0) * 0.35, ay + (y1 - y0) * 0.08), fill=255)
    else:
        draw.ellipse((x0, y0, x1, y1), fill=255)
    texture = np.clip(
        np.array(color, dtype=np.float32)
        + rng.normal(0, 28, (h, w, 1)).astype(np.float32)
        + np.indices((h, w))[1][..., None].astype(np.float32) % 37,
        0,
        255,
    ).astype(np.uint8)
    obj = Image.fromarray(texture, "RGB")
    if canvas.mode == "RGBA":
        obj = obj.convert("RGBA")
    canvas.paste(obj, (0, 0), mask)
    return canvas


def _jpeg(image: Image.Image, name: str, **kw: object) -> None:
    image.convert("RGB").save(OUT / name, format="JPEG", quality=85, **kw)


def main() -> None:
    good = _object()
    _jpeg(good, "good_front.jpg")
    _jpeg(_object(seed=2, box=(0.22, 0.12, 0.62, 0.9), arm=-2.0), "good_back.jpg")
    _jpeg(_object(seed=3, box=(0.36, 0.2, 0.6, 0.85), arm=None), "good_left.jpg")
    _jpeg(_object(seed=4, box=(0.42, 0.25, 0.66, 0.9), arm=None), "good_right.jpg")
    _jpeg(
        _object(color=BLUE, shape="ball", box=(0.3, 0.2, 0.7, 0.8), seed=5, arm=None),
        "other_object.jpg",
    )
    _jpeg(good.transpose(Image.Transpose.FLIP_LEFT_RIGHT), "mirrored_front.jpg")
    _jpeg(good.resize((600, 450), Image.Resampling.LANCZOS), "low_res.jpg")
    _jpeg(good.filter(ImageFilter.GaussianBlur(6)), "blurry.jpg")
    _jpeg(Image.eval(good, lambda v: int(v * 0.12)), "dark.jpg")
    _jpeg(_object(box=(0.45, 0.42, 0.52, 0.56), seed=6), "small_subject.jpg")
    _jpeg(_object(box=(0.6, 0.15, 1.15, 0.9), seed=7), "cropped.jpg")
    blocks = np.random.default_rng(8).integers(0, 255, (H // 16, W // 16, 3), dtype=np.uint8)
    busy = Image.fromarray(blocks, "RGB").resize((W, H), Image.Resampling.NEAREST)
    busy.paste(good.crop((300, 150, 720, 660)), (300, 150))
    _jpeg(busy, "busy_background.jpg")

    # Stored rotated 90 degrees with EXIF Orientation=6 ("rotate 90 CW to display").
    rotated = good.rotate(90, expand=True)
    exif = Image.Exif()
    exif[0x0112] = 6
    _jpeg(rotated, "rotated_exif.jpg", exif=exif.tobytes())

    _object(background=None, seed=9).save(OUT / "transparent.png", format="PNG")
    Image.new("RGB", (800, 600), (128, 128, 128)).save(OUT / "blank.png", format="PNG")
    good.resize((200, 150)).save(OUT / "tiny.png", format="PNG")

    data = (OUT / "good_front.jpg").read_bytes()
    (OUT / "corrupt_truncated.jpg").write_bytes(data[: len(data) // 3])
    (OUT / "not_an_image.jpg").write_bytes(b"This is plain text pretending to be a JPEG.\n" * 20)
    (OUT / "fake_heic.heic").write_bytes(b"\x00\x00\x00\x18ftypheic" + b"\x00" * 64)

    # 20000 x 20000 one-bit image: about 400 megapixels that compresses to a few KB.
    Image.new("1", (20000, 20000), 0).save(OUT / "bomb.png", format="PNG", optimize=True)

    frames = [good.resize((400, 300)), good.resize((400, 300)).rotate(10)]
    buf = io.BytesIO()
    frames[0].save(buf, format="WEBP", save_all=True, append_images=frames[1:], duration=100)
    (OUT / "animated.webp").write_bytes(buf.getvalue())
    good.save(OUT / "good_front.webp", format="WEBP", quality=85)
    print("fixtures written to", OUT)


if __name__ == "__main__":
    main()
