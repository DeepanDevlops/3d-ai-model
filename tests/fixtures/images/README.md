# Synthetic image fixtures (Phase 3)

Drawn by `generate.py` (deterministic); none is a photo, a person or a customer image.
Regenerate with `.venv/bin/python tests/fixtures/images/generate.py`.

| File | Expected preflight result |
|---|---|
| good_front.jpg, good_back.jpg, good_left.jpg, good_right.jpg, good_front.webp | Accepted, no findings |
| other_object.jpg | Accepted; with the good views: VIEWS_MAY_SHOW_DIFFERENT_OBJECTS |
| mirrored_front.jpg | Accepted; with good_front: POSSIBLY_MIRRORED |
| low_res.jpg | LOW_RESOLUTION |
| blurry.jpg | IMAGE_BLURRY |
| dark.jpg | UNDEREXPOSED |
| small_subject.jpg | SUBJECT_TOO_SMALL |
| cropped.jpg | SUBJECT_CROPPED |
| busy_background.jpg | BACKGROUND_COMPLEX |
| rotated_exif.jpg | ORIENTATION_CORRECTED (stored sideways with EXIF orientation 6) |
| transparent.png | TRANSPARENT_BACKGROUND |
| blank.png | IMAGE_BLANK (blocking) |
| tiny.png | Rejected: IMAGE_TOO_SMALL |
| corrupt_truncated.jpg | Rejected: CORRUPT_IMAGE |
| not_an_image.jpg | Rejected: UNSUPPORTED_FORMAT (text with a .jpg name) |
| fake_heic.heic | Rejected: UNSUPPORTED_FORMAT with a HEIC hint |
| bomb.png | Rejected: IMAGE_TOO_MANY_PIXELS (20000×20000, ~50 KB) |
| animated.webp | Rejected: ANIMATED_IMAGE_UNSUPPORTED |
