# Diagnostic runner and audit of the 120/120 claim

The previous result is a valid **local image OCR development regression**, not evidence of real-camera population accuracy. `backend/scripts/check_robustness.py` instantiates `PaddleEngine` and `RecognitionService`, reads image bytes, and calls production recognition. It does not replace detection, recognition, or extraction with fixture text. Each inference receives bytes, MIME type, a random UUID and the diagnostics flag. The service receives neither the fixture filename nor expected values, layout/state metadata, or the manifest. Expected annotations are read for comparisons after recognition. Fixture generation and reference names are not imported by application inference modules.

The benchmark comprises **24 images derived from six authored cards/identities and six schematic layouts**, four augmentations each. These are not 24 independent identities or six official state designs. The 120 printed-field annotations include:

| Field | Annotations |
|---|---:|
| License number | 24 |
| Date of birth | 24 |
| Expiry | 24 |
| First name | 8 |
| Given names | 12 |
| Family name | 20 |
| Full name | 4 |
| Suffix | 4 |

Issuer and document type are separate checks, outside the 120 field count. Four full-name-only variants lack independent first/given and family annotations and cannot prove complete critical extraction. Parser Evidence tests and browser failure mocks are separate suites; they do not contribute to 120/120. Six identities, repeated typography and layouts already used during development create limited evidence even without an answer leak. Newly found compound-name boundary failures show that the generic label rules had gaps not exposed by those six layouts. No production rule should memorize new fixture names to close that gap.

## Two paths that must remain separate

`python -m evaluation.diagnose` loads the shared dataset readiness validator, runs actual production OCR and, when supplied, a separately labelled reference-text/position path. The reference path calls the same production `read_evidence`/extractor and validation functions directly. It bypasses detector/recognizer intentionally and can locate a mapping defect, **never establish end-to-end OCR success**. Authored synthetic references are labelled `authored`, not human verified. Real camera/scan/specimen references require actual human reviewers and the image SHA256.

Reference contract:

```json
{
  "annotation_status": "human_verified",
  "reviewers": ["opaque-reviewer-identifier"],
  "image_sha256": "64-lowercase-hex-digits",
  "coordinate_space": "original_exif_oriented",
  "tokens": [
    {"id": "token-1", "text": "printed text", "bbox": [[10,10],[100,10],[100,30],[10,30]]}
  ],
  "field_token_ids": {"given_names": ["token-1"]}
}
```

An authored synthetic reference instead uses `annotation_status: authored` and a nonempty `author`; this is refused for real/specimen sources. Coordinates refer to the image after EXIF transpose. A perfect-recognition score of 1 is an explicit isolation assumption for this diagnostic path, not an observed OCR confidence or calibrated accuracy. It is not used for automatic acceptance metrics.

For a failing full image, an optional independently specified `diagnostics.manual_crop` runs actual OCR on the crop. A successful crop establishes context/crop sensitivity, not by itself whether the underlying defect was resolution, area selection, or removal of a competing label. The runner keeps it outside full-image success metrics.

## Outputs and privacy

- `records.json` and per-case `actual.json`, `oracle.json`, `manual_crop.json`, and `errors.json` contain private source values/evidence and use mode0600 in a private output directory.
- Error records identify sample/card group, field, expected/observed value, relevant actual OCR text/boxes, reference boxes, timing and an evidence-supported first-stage hypothesis.
- Shareable reports contain aggregate counts, source/config/input fingerprints and stage/resource summaries. Four partitions remain distinct: `camera_real`, `scan_real`, `official_specimen`, `synthetic`.
- Empty real manifests produce `not_run`, null accuracy and no model loading. They never become zero-accuracy or perfect-accuracy runs.
- Baseline and current source run in separate Python subprocesses, avoiding accidental reuse of cached application modules. The same input fingerprints must match for a paired comparison. Individual failures remain in their actual OCR denominator. Reference successes are reported only as diagnostic counts.
- Process high-water RSS includes prior calls; it is not a per-call memory peak. Primary per-image timing excludes its later reference/manual-crop diagnosis. These small diagnostic timings do not replace the user click-to-visible browser benchmark.

```sh
.venv/bin/python -m evaluation.diagnose PRIVATE/manifest.json \
  --baseline-app-root FROZEN_BACKEND_SOURCE --app-root backend \
  --output-dir artifacts/private/paired-diagnosis \
  --report docs/ocr/followup/paired-development.json

.venv/bin/pytest -q evaluation/tests/test_diagnose.py
```

When rights allow local inference but truth is not human reviewed yet, use `--exploratory`. It still rejects pending/rejected authorization, does not run an oracle or compare expected values, and publishes `accuracy: null` with `not_scored_pending_human_review`. Actual predictions remain private for later human annotation. This mode does not convert a specimen into a real-camera benchmark:

```sh
.venv/bin/python -m evaluation.diagnose PRIVATE/approved-specimen-draft.json \
  --exploratory --output-dir artifacts/private/specimen-exploration \
  --report docs/ocr/followup/specimen-exploratory.json
```

The diagnostic tests use simulated outputs to verify attribution and metric separation. They are not model-accuracy tests. Actual runs must be labelled by source kind, split, annotation status, unique card groups and whether layouts were used in development.
