# Camera capture revision — 25 November 2026

This is the earlier camera-specific result. The later [general robustness revision](GENERAL_ROBUSTNESS_REPORT.md) adds generic name handling, orthogonal orientation recovery and a second local recognizer. The previous Texas city-space mismatch now passes in the [six-input follow-up](before-after/general-six-after.json); the original failed report below remains historical evidence.

The reported input is a camera photograph of a phone displaying a license inside a news article. The exact new camera JPEG was not available to this session. The supplied Maryland example was read in place and rendered into a controlled phone/news scene in memory; its source and derived portrait image were not added to the repository. These simulated captures are regression tests, not measurements of the user's exact photo or nationwide accuracy.

The first preprocessing pass could select the portrait phone boundary instead of the smaller card. Small labels disappeared at full-frame OCR scale, surrounding article text entered the reading, and jurisdiction classification depended on percentages of the entire photograph. A tall signature token could also bridge neighboring label/value rows. A fuzzy neighboring label could become the inline value for license class.

The pipeline now proposes small document regions from a short license title plus a credential field/value cluster, using nested contours when available and OCR extents otherwise. It rereads at most two crops from the original camera pixels. Selection compares supported critical fields, important details, issuer evidence and OCR scores; scores remain uncalibrated. A weaker crop cannot replace a reading with more critical values. OCR-only regions retain an unconfirmed-edge warning. Separate supported cards require a new single-card image instead of choosing an identity.

Jurisdiction headers are associated with a nearby title, including a bounded single OCR error in a complete state name. Prose, addresses and isolated postal abbreviations do not establish the issuer. Row grouping uses typical text geometry so signatures do not join labels with values below. Recognized neighboring labels, including fuzzy ones, bound inline values. Returned evidence and field boxes use a composed transform back to the original upload; article text outside the selected region is excluded.

Camera capture now takes the current video preview frame at its exact width and height, using JPEG quality 0.95 and a 1920×1080 ideal stream request. The native still-photo path was removed after reported capture delays and portrait orientation differing from the preview. Capture preserves the preview orientation without forcing a rotation. Visible fields and exports continue to contain only important nonempty details. The screenshot's old wording was absent from both current source and the served JavaScript; an already-open page needs one refresh to load the current client. The app does not reload an active document automatically.

Run the real CPU model regression with camera simulations:

```sh
.venv/bin/python -m dotenv -f backend/.env run -- .venv/bin/python \
  backend/scripts/check_ocr_regression.py --camera-scenes \
  --maryland-example '/path/to/the-supplied-example.webp' \
  --report /private/tmp/clearline-camera-regression.json
```

Expected annotations remain test assertions only. Production code contains no specimen field values or Maryland-specific card coordinates. Camera resolution, focus, reflections, physical optics and unreadable text still require testing with the original capture. Raw values remain available for manual review; absent names and dates are not invented.

Verified results:

| Real CPU OCR input | Exact annotated fields |
| --- | --- |
| Authored Maryland, cropped | 18/18 |
| Authored Texas, cropped | 16/16 |
| Supplied Maryland, cropped | 15/15 |
| Authored Maryland, simulated camera | 18/18 |
| Authored Texas, simulated camera | 15/16 |
| Supplied Maryland, simulated camera | 15/15 |

The controlled supplied-camera scene improved from 7/10 to 10/10 important printed details; the 15-annotation set also includes physical attributes and assertions that first/middle names remain null. A real browser/proxy/model run passed those 15 assertions, signed manual correction, compact 11-field export, deduplication and reset with zero browser errors. Backend/evaluator tests: 172 passed; browser tests: 17 passed. Typecheck, lint, production build and Ruff passed.

The remaining Texas camera mismatch is a space: the model reads `OTHERCITY` instead of `OTHER CITY`. Twelve private line-crop experiments recovered the space in two variants, but incorrect variants scored higher. No expected-value-dependent correction was added. The strict six-input OCR report therefore deliberately remains `passed: false` for that one mismatch; it is separate from the passing implementation tests.

Evidence: [strict OCR regression](before-after/camera-regression.json), [important-field before/after](before-after/camera-before-after.json), [real browser run](before-after/live-camera-simulation.json). The saved [UI screenshot](../ui-ux/camera-revision.png) uses the authored specimen only.
