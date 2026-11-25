# Urgent OCR quality and extraction revision — 25 November 2026

## Scope and evidence

The latest report describes a small license displayed inside a phone photograph, with only one of five critical values populated. The exact new `camera-capture.jpg` was unavailable to this session. That specific capture was therefore not claimed as reproduced or verified.

To test the failing conditions rather than reuse only successful cropped images, this revision adds 18 fixed-payload real CPU OCR tests: six schematic layouts and the supplied Maryland example, each photographed inside a simulated portrait device and on a textured table with perspective and hand-like background shapes; two smaller-card resolution probes; and two negative quality cases. The ordinary embedded cards are about 650–800 pixels wide inside a 2400×1600 photograph. The additional probes use 470-pixel and 500-pixel card widths. These are controlled scenes, not a camera optics benchmark or evidence that an official state design is supported.

The supplied image is read in place. Its original and derived portrait images remain outside the repository in a private temporary directory. Only numeric results and the fictitious printed example values are saved in the report. All 18 before/after image hashes match. Expected annotations are consulted only after inference and are never passed to production OCR or extraction code. Null-preservation checks do not increase printed-field accuracy.

## Confirmed root causes

1. **Skewed bounding boxes broke label/value association.** On a table scene the OCR correctly read the family-name label, `VAN DERMEER`, the given-name label and `ELENA ROSE`. Axis-aligned bounds overlapped between neighboring rows. The parser rejected the real surname and selected `ELENA ROSE` for both surname and given names. This was an extraction bug, not unreadable input.
2. **Street and city rows overlapped in the same geometry.** The street's bounding-box bottom fell below the next city row's top. The old relative-gap threshold rejected a visible `TEST CITY OR 97035` line. This affected multiple layouts and the Maryland example, even when the second model recognized all spaces correctly.
3. **The automatic ROI proposal depended on first-pass OCR.** On the smaller California probe, the model read `CALIFORNIA`, a fused `DRIVERLICENSE`, a given name and an expiration date, but no useful document-region proposal was returned. Whole-frame attempts consumed the bounded budget; only one of nine annotated details was correct. A diagnostic manually selected native crop recovered all nine using the same frozen OCR implementation. This demonstrates a localization/configuration gap; it does not count as automatic detection success.
4. **Fused titles were handled inconsistently.** Field-label matching tolerated missing spaces, while document/region title recognition still required a space in `DRIVER LICENSE`.
5. **A short weak identifier candidate could be accepted.** The small California failure returned `02` as a license number. The generic `DL` marker should not turn a short header artifact into a supported identifier.
6. **Some faint labels are genuinely not recognized reliably at the available resolution.** The 500-pixel Maryland probe contains recognizable date values, but its birth/issue/expiry labels are omitted or damaged in multiple attempts. Assigning those dates from their chronological order would invent their meaning. This case must retain nulls/review and request a tighter or sharper input instead.

Raw OCR tokens, polygons, selected/rejected candidates, model passes and full API-shaped results were captured privately for each case. The structured values were already wrong or null before frontend rendering, confirming the observed failures were not caused by a frontend key mismatch.

## Implemented changes

- Text-layout association uses the common baseline angle of eligible OCR lines. Row/column calculations operate in a corrected layout frame while the raw OCR polygons and returned original-image evidence remain unchanged.
- OCR-independent visual contour proposals can inspect a smaller rectangular card even when its title/labels are weak in the first pass. They are proposals, not assertions of document identity. A crop must earn adoption through real OCR and structured field evidence.
- Complete fused license titles are recognized consistently, and weak short `DL` artifacts are rejected.
- Crop selection protects strongly supported text that would otherwise fall outside the proposed region. It retains original pixels and composes coordinate transforms back to the upload.
- Missing typed details already recognized in an earlier reading can be retained with their original evidence transformed into the final frame. This does not overwrite a populated contradictory field or manufacture missing text; uncertain recovered readings remain marked for review.
- One local grayscale contrast retry is available only for an established license with supported identifier/names, multiple date-like text regions and missing birth/expiration associations. It remains inside the existing reading budget. It is not a default whole-image filter.
- Attribute-code validation rejects calendar-date strings, preventing an issue date from becoming an endorsement or license class.
- Field assessment distinguishes unresolved label/value association, date text without a field association, validation failure and lack of supported evidence. A missing result does not assert that the printed value is absent.
- Text touching a source-photo or processed-crop edge is marked for review with a specific recapture/crop recommendation. An observed partial name is not expanded into the hidden complete name.
- Existing bounded orientation, higher-resolution detection and two local recognition models remain available. No expected person, date, identifier or state-specific card coordinates were introduced into production.
- The existing two-panel interface now provides a user-confirmed crop editor, preserving the original file in session memory and resuming automatic OCR once on Apply. Local dimension/lighting/softness guidance is advisory. Returned boundaries are suggestions, OCR regions can be inspected directly, and scan time is actual elapsed time without invented progress percentages.
- Nonempty physical/other details are available in a collapsed section with manual correction. The default JSON remains compact; an explicit checkbox includes those additional read details. Fast preview-frame capture, 1920×1080 ideal settings and JPEG quality 0.95 remain unchanged.

The original input remains available as a safe fallback. OCR-only or visual-only bounds remain unconfirmed until supported; an uncertain crop must not be presented as a verified card boundary. Upscaling changes the input scale but cannot reconstruct detail that was absent from the camera image.

## Strict before/after results

| Measure, same inputs | Frozen baseline | Revised pipeline |
| --- | --- | --- |
| Exact printed-data target cases | 8/16 | 15/16 |
| Exact printed fields | 126/159 | 156/159 |
| Exact printed name fields | 29/32 | 32/32 |
| Cases with all printed names exact | 14/16 | 16/16 |
| Original basic negative quality/no-fabrication checks | 2/2 | 2/2 |
| Additional partial-edge review/recapture regression | 0/1 | 1/1 |

| Target | Before | After |
| --- | --- | --- |
| Florida small phone | 7/10; city/state/ZIP missing | 10/10 |
| Florida table/perspective | 9/10; surname incorrectly taken from given names | 10/10; surname recovered |
| California 470-pixel resolution probe | 1/9 | 9/9 |
| Maryland 650-pixel small phone | 10/14 | 14/14 |
| Maryland table/perspective | 11/14 | 14/14 |
| Maryland 500-pixel resolution probe | 6/14 | 11/14 |

The 18-input strict report deliberately remains `passed: false` because not every annotated printed value was recovered. It must not be relabeled as complete success. The two negative cases—severe blur and values cut off by the frame—remain separate from the positive printed-field denominator. A further inspection found that the original limited checks allowed the observed clipped prefix `AN` to remain marked `extracted`. The added edge regression applies the same stronger checks to the saved baseline response and the final response: the final prefix remains `AN`, now `needs_review`, with `TEXT_AT_IMAGE_EDGE` and `recapture_recommended: true`. No hidden characters are reconstructed. That one case was rerun after the boundary-warning change; its input hash is unchanged.

The final 18-case set used 3–6 general OCR calls per image, below the configured budget of seven, and no short-attribute retries. Observed CPU durations were 4.85–12.64 seconds, median 8.17 seconds; the frozen baseline median was 8.20 seconds. These runs include model loading and concurrent local work, and the baseline used two batches. The small median difference is not a speed claim or an SLA.

## Remaining limits and priorities

The 650-pixel Maryland scene now retains its earlier typed `Se`/`M` reading, with review status and mapped evidence, and returns all 14 annotated values. The final 500-pixel scene still lacks birth-date and expiration-date associations and sex. Its three date strings are visible in OCR, but the birth/expiry labels are not recognized sufficiently to establish which field they belong to. Those values remain null; they are not assigned from their year or chronological order. A manually annotated diagnostic crop improved this input only to 9/14 with the frozen implementation. The final automatic crop plus conditional contrast attempt returns 11/14, so cropping and upscaling alone are not sufficient.

Three additional image-appearance experiments used the selected 500-pixel scene crop reconstructed from its original pixels and recorded homography. They are diagnostic experiments, excluded from the automatic before/after score. Their comparison justified one conditional grayscale attempt; the other variants were not made defaults:

| Local crop appearance | Actual label/value recovery | Limitation |
| --- | --- | --- |
| LAB lightness CLAHE, clip 1.5, 8×8 tiles | No additional target fields | Still 9/14 annotated fields |
| Grayscale CLAHE, clip 1.3, 8×8 tiles | `Date of hssue` and `Classificat` genuinely support issue date and class | 11/14 target fields; birth/expiry/sex labels still absent |
| Grayscale plus mild unsharp, sigma 0.8 and weight 1.3 | Issue-date and class labels recover | City/state/ZIP become unresolved |

Both grayscale experiments also exposed another candidate-validation bug: the generic attribute-code screen accepted an actual date as an endorsement value. That is not additional extracted information. Date-shaped text is now rejected for class/restriction/endorsement codes before the conditional retry is used. No tested appearance variant recovered the missing birth or expiration labels. The final small Maryland probe uses six of seven general reading calls, preserving previously supported readings.

Priorities are to validate authorized real captures across designs, lighting, glare and occlusion; calibrate quality/review thresholds on held-out data; and use the optional crop/recapture flow when label resolution is insufficient. A more advanced document detector is justified only if it demonstrates a repeatable benefit against this OpenCV baseline. Six schematic state headers are test contexts, not six verified official designs. Nationwide and arbitrary-photo accuracy remain unmeasured.

## Modified source and verification paths

| Area | Source |
| --- | --- |
| Source-preserving layout geometry and association | [tokens.py](../../backend/app/extraction/tokens.py), [spatial.py](../../backend/app/extraction/spatial.py) |
| Typed candidate rejection and fused title recognition | [candidates.py](../../backend/app/extraction/candidates.py), [jurisdictions.py](../../backend/app/classification/jurisdictions.py) |
| Visual ROI proposals and safe selection | [regions.py](../../backend/app/preprocessing/regions.py), [visual_recovery.py](../../backend/app/services/visual_recovery.py), [document_reading.py](../../backend/app/services/document_reading.py) |
| Bounded image attempts and prior-evidence retention | [robust_recognition.py](../../backend/app/services/robust_recognition.py), [prior_readings.py](../../backend/app/services/prior_readings.py), [recognition.py](../../backend/app/services/recognition.py) |
| Conditional contrast and supported secondary physical attributes | [robustness.py](../../backend/app/ocr/robustness.py), [model_consensus.py](../../backend/app/services/model_consensus.py) |
| Non-text extraction diagnosis and edge warnings | [assessment.py](../../backend/app/services/assessment.py) |
| Optional crop adjustment and local preflight quality feedback | [crop-editor.tsx](../../frontend/components/crop-editor.tsx), [image-preflight.ts](../../frontend/lib/image-preflight.ts), [ocr-workspace.tsx](../../frontend/components/ocr-workspace.tsx) |
| Boundary/evidence interaction and optional extra fields | [image-preview.tsx](../../frontend/components/image-preview.tsx), [result-fields.tsx](../../frontend/components/result-fields.tsx), [result-presentation.ts](../../frontend/lib/result-presentation.ts) |

Targeted implementation checks cover [visual recovery](../../backend/tests/test_visual_recovery_service.py), [prior readings](../../backend/tests/test_prior_readings.py), [extraction assessment](../../backend/tests/test_extraction_assessment.py) and [browser crop adjustment](../../frontend/tests/crop-adjustment.spec.ts). The protected diagnostic traces contain the actual before/after OCR tokens and coordinates; they are not production logs.

Final verification:

- **306 backend/evaluator tests** and **21 browser tests** passed; Ruff, frontend typecheck/lint, production build and OpenAPI contract verification passed.
- The previous 24-image varied-layout OCR set remained **24/24 cases, 120/120 printed fields**; the six cropped/camera regressions also passed their existing assertions.
- The original authorized Maryland source passed **15/15 assertions** through the actual browser, proxy and local OCR API, including populated name/date/address controls, signed correction, preserved evidence and compact JSON download. The two expected null name components are included in those 15 assertions and are not additional recognized text. [Browser result](before-after/urgent-maryland-live.json).
- An additional browser check used the authored 470-pixel California scene and a deliberate crop selection: **9/9 fields before and after**, original 2400×1600 input, lossless 505×341 crop, exactly one automatic rescan on Apply, and no browser errors. Annotation coordinates simulated the test user's manual selection; this is not an automatic-detection accuracy measurement. [Crop result](before-after/urgent-crop-live.json).
- Screenshots use only authored specimens: [review interface](../ui-ux/urgent-quality-review.png) and [crop editor](../ui-ux/urgent-crop-adjustment.png). No portrait-bearing source screenshot was saved in the repository.

Prioritized follow-up:

1. Obtain and independently annotate the exact camera JPEG reported as one of five critical values, so that the precise failure can be compared against this revision.
2. Benchmark authorized real captures across state/design generations and camera conditions; measure critical-field errors and false acceptance separately from OCR score.
3. Calibrate crop/recapture/review thresholds and evaluate a learned document detector or layout model only against a measured residual failure. Do not infer unresolved date roles or claim verified state coverage from schematic fixtures.

Evidence: [frozen baseline](before-after/urgent-baseline.json), [final real OCR](before-after/urgent-after.json), [first intermediate revision](before-after/urgent-after-first.json), [bounded appearance experiment](before-after/urgent-appearance-summary.json), and [test runner](../../backend/scripts/check_small_card_quality.py).

To run identical inputs after private fixture generation:

```sh
.venv/bin/python backend/scripts/check_small_card_quality.py --generate-only \
  --maryland-example '/path/to/the-authorized-example.webp'
.venv/bin/python backend/scripts/check_small_card_quality.py --reuse-fixtures \
  --report /private/tmp/clearline-urgent-after.json
```

For a controlled baseline, pass `--app-root` pointing to a frozen source directory containing `app/` and `profiles/`. Detailed OCR responses are written only to a private temporary directory.
