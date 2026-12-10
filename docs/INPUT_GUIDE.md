# Input guide: reference images and preflight checks (Phase 3)

This guide covers what users may upload, what the server checks, and what every finding means.
The checks help users give the reconstruction model the best input it can get. **They do not
guarantee an accurate 3D result.** Nothing here estimates "quality scores".

## What to upload
- **1 photo** (single-image mode) or **2–4 photos of the same object** (multi-view mode, D-04).
- Formats: **JPEG, PNG, WebP.** HEIC/HEIF/AVIF, GIF, TIFF and animated images are refused with a
  message telling the user how to convert them.
- Limits (configurable, D-37): up to **20 MB** per file, up to **40 megapixels**, at least
  **256 px** on the short side. 1024 px or more on the short side is recommended.
- Label every photo with the side it shows: `front`, `back`, `left`, `right`, `top`, `bottom`.
  Each label is used at most once per project. **Upload order is never used to guess labels.**
- Good photos: the whole object visible with a small margin, sharp focus, even light, a plain
  background that contrasts with the object, no mirroring (selfie cameras often mirror).

Whether a chosen model can use several views is decided later by the router (Phase 4) from the
model's declared capabilities. Single-view models are never presented as multi-view.

## How a file is processed
1. `POST /projects/{id}/uploads` declares type and size; the API returns a signed, single-use PUT
   URL (10 min). The client never chooses a storage location.
2. The bytes go to a quarantine area. Their size must equal the declared size.
3. `POST …/uploads/{upload_id}/complete` runs the **image sandbox**: a separate, isolated Python
   process with an empty environment, CPU/memory/file-size limits and a 30 s timeout (D-36).
   It checks, in order: file size → magic bytes (file names and declared types are ignored) →
   header dimensions against the pixel limit (decompression-bomb guard) → single frame → full
   decode → minimum size.
4. Accepted files are stored three ways (D-35):
   - **original**: byte-for-byte as uploaded (kept, never modified; download is offered as an attachment);
   - **normalized**: EXIF orientation applied, converted to sRGB, long side ≤ 4096 px, PNG,
     **all metadata removed** (EXIF incl. GPS, XMP, ICC);
   - **thumbnail**: 512 px WebP, no metadata.
5. Rejected files are deleted at once; nothing derived is kept. The rejection is audited.

## Findings
Each finding has a `code`, a `severity`, a plain-language `message` and an `action`.

- **blocking**: must be fixed before the inputs can be confirmed. Never overridable.
- **advisory**: the user may continue after ticking "I understand, use it anyway" for that
  specific finding (IN-08). Acknowledgements are stored with the confirmation and audited.
- **info**: no action needed.

### Rejections (file refused, HTTP 422 / 413)
| Code | Meaning | What the user should do |
|---|---|---|
| FILE_TOO_LARGE | Over the size limit | Export at lower quality/resolution |
| UNSUPPORTED_FORMAT | Not JPEG/PNG/WebP by content (HEIC gets a specific hint) | Export as JPEG/PNG |
| CORRUPT_IMAGE | Cannot be decoded (truncated, damaged) | Re-export from the photo app |
| IMAGE_TOO_MANY_PIXELS | Over the pixel limit (incl. decompression bombs) | Resize, e.g. 4000 px long side |
| ANIMATED_IMAGE_UNSUPPORTED | More than one frame | Upload a still photo |
| IMAGE_TOO_SMALL | Short side under the minimum | Use a higher-resolution photo |
| IMAGE_PROCESSING_FAILED | The sandbox crashed or timed out | Re-export as JPEG/PNG |
| DUPLICATE_IMAGE (409) | The exact same file is already in the project | Upload a different view |

### Per-image findings
| Code | Severity | Trigger (initial threshold) |
|---|---|---|
| IMAGE_BLANK | blocking | Luminance std < 3, or > 99.5 % transparent |
| LOW_RESOLUTION | advisory | Short side < 768 px |
| IMAGE_BLURRY | advisory | Laplacian variance ÷ intensity variance of the subject area < 0.05 |
| UNDEREXPOSED / OVEREXPOSED | advisory | Subject mean luminance < 55 / > 225, or > 50 % clipped pixels |
| BACKGROUND_COMPLEX | advisory | Border colours too varied to separate the subject; occupancy is then reported as unknown, not guessed |
| SUBJECT_TOO_SMALL | advisory | Subject bounding box < 8 % of the frame |
| SUBJECT_CROPPED | advisory | Subject touches the frame edge |
| ORIENTATION_CORRECTED | info | EXIF orientation ≠ 1 was applied |
| TRANSPARENT_BACKGROUND | info | Alpha channel used as the subject mask |
| IMAGE_DOWNSCALED | info | Working copy reduced to 4096 px; original kept |
| COLOR_PROFILE_IGNORED | info | Embedded ICC profile could not be applied |
| SUBJECT_CLASS_UNKNOWN | info | No subject classifier is installed (IN-06) |

### Set findings
| Code | Severity | Trigger |
|---|---|---|
| NO_IMAGES | blocking | Nothing uploaded |
| SINGLE_MODE_NEEDS_ONE_IMAGE | blocking | Single mode with ≠ 1 image |
| MULTI_MODE_NEEDS_TWO_IMAGES | blocking | Multi-view mode with < 2 images |
| VIEW_ROLE_MISSING | blocking | Multi-view image without a label |
| VIEWS_NEARLY_IDENTICAL | advisory | 64-bit dHash distance ≤ 2 |
| POSSIBLY_MIRRORED | advisory | One image's mirrored dHash is within 1 bit of another's (and they are not near-identical) |
| VIEWS_MAY_SHOW_DIFFERENT_OBJECTS | advisory | Hue histograms of the subjects differ by L1 ≥ 1.2 (low confidence; grey or dark images give no opinion) |

Any change (add, remove, relabel) returns the inputs to **draft** and clears acknowledgements.
Exact duplicates and duplicate labels are refused outright.

## Honest limits of these checks
- All checks are simple image statistics, **not** machine learning. The thresholds were set on
  the synthetic fixtures in `tests/fixtures/images` only and **must be recalibrated** on the real
  benchmark set (BEN-01, Phase 5) before they are relied on.
- The subject mask is a border-colour heuristic. It fails on busy backgrounds (reported as
  `BACKGROUND_COMPLEX`), and on objects the same colour as the background.
- The mirror check cannot tell a mirrored photo from a genuinely symmetric object, so it is only
  advisory. The cross-object check uses colour only.
- **Subject type is always `UNKNOWN`.** The `SubjectAnalyzer` interface
  (`packages/imaging/src/image2mesh_imaging/subject.py`) exists; a real classifier needs a
  licence-reviewed model and approval.
- **Enhancement (denoise, upscale) is not implemented.** The API reports
  `enhancement: "not_available"` and the UI says photos are used as uploaded. If added later it
  must be optional, keep the original, show original vs enhanced, and must never claim to
  recover hidden detail (PB Phase 3).
- Customer images are never used for training (no training pipeline exists; opt-in would be
  required, PRD §12).
