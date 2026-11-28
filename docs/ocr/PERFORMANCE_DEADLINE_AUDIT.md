# Backend performance and deadline audit — 2026-11-28

The local processing path became faster on the fixed development cohort while retaining all expected values. The normal-photo p50 target of 2 seconds has **not** been reached. This small synthetic experiment does not establish production percentiles, 99% automatic accuracy, or coverage of real state designs.

## Measured comparison

Reports: [before](before-after/audit-performance-before.json), [after](before-after/audit-performance-after.json). One fresh process runs California once with cached model files but no loaded model, followed by four unchanged images twice each. Images are decoded and inferred on every request; there is no result cache. Cold and warm measurements are separate. No other audit process ran Paddle inference concurrently.

| Direct service wall latency | Before | After |
| --- | ---: | ---: |
| Cold process, cached files, n=1 | 7,377.18 ms | 3,237.15 ms |
| Warm, all conditions, n=8: p50 | 6,351.48 ms | 2,425.12 ms |
| Warm, all conditions, n=8: p95 | 8,958.46 ms | 4,511.80 ms |
| Warm, all conditions, n=8: p99 | 8,961.63 ms | 4,513.36 ms |
| Warm clean/light-camera simulation, n=6: p50 | 6,267.85 ms | 2,371.89 ms |
| Warm clean/light-camera simulation, n=6: p95 | 6,412.66 ms | 2,462.41 ms |
| OCR adapter calls over all nine requests | 27 | 11 |
| Expected printed field exact matches | 45 / 45 | 45 / 45 |
| Expected issuing-state matches | 9 / 9 | 9 / 9 |
| Responses requiring review | 9 / 9 | 9 / 9 |

Automatic acceptance coverage remains 0%; acceptance precision has no accepted denominator. Exact field matches on review-only results are not successful automatic processing. There are four unique authored identities/layouts, representing CA, VA, NY, and FL. Repeated requests are correlated observations, not nine independently sampled identities. The rotated NY image is included in every all-condition denominator. Percentiles use linear interpolation and are unstable with these small counts.

Hardware: macOS 27.2.1 arm64, 18 logical CPUs, 48 GiB RAM. PaddleOCR 3.7.0, PaddlePaddle 3.0.0, OpenCV contrib 4.10.0.84, NumPy 2.2.6. CPU device; `PP-OCRv5_mobile_det` + `en_PP-OCRv4_mobile_rec`; configured alternate `en_PP-OCRv5_mobile_rec`. Peak RSS observed between calls increased from 1,624.6 to 1,687.0 MiB; this is not a within-call peak-memory measurement. Process CPU time summed over the same nine requests fell from 62,124.2 to 27,512.3 ms. No memory optimization is claimed.

The final warm median primary OCR time is 2,261.68 ms; decoding/preprocessing is 10.45 ms, initial layout extraction 4.46 ms, document-region checks 3.30 ms, and image crops 18.29 ms. These separately calculated stage medians do not sum to the median total. Native OCR dominates this cohort. HTTP, browser rendering, and user-to-result timing belong to the separate browser experiment.

## Causes and implementation

`services/recognition.py` previously reread already complete OCR text clusters and always invoked the alternate recognizer when calls remained. Clean samples used three full OCR adapter calls. Complete strong readings now retain one primary pass while still checking supported regions for multiple cards. Rotation recovery also avoids a redundant crop after the corrected reading already supplies the critical values. Adaptive secondary inference runs for missing or weak critical evidence or an unresolved issuer. `OCR_ALTERNATIVE_READING_POLICY=always` keeps a controlled consensus comparison available within the same time budget.

Skipping a secondary model may forgo a useful disagreement or word-boundary correction on a confidently wrong primary reading. No regression was observed on this cohort; the broader accuracy tradeoff remains unverified. Existing consensus regression tests explicitly select `always`. Adaptive completeness never enables automatic acceptance: scores remain uncalibrated and layouts unverified.

`ReadingBudget` now covers every OCR adapter call, including short-attribute refinement, and records actual attempted call timings. After each call it uses observed elapsed cost plus a 250 ms finishing reserve to avoid starting a retry that is unlikely to fit. This scheduling estimate is not a calibrated latency guarantee. The prior two-attempt refinement cap remains in force. Total duration is recorded after validation, assessment, and optional diagnostics rather than before them.

`core/config.py` caps the effective processing budget at 10 seconds even if an old environment still requests 90 seconds. The ASGI middleware records OCR admission before body reading/multipart parsing; body reading, admission, preprocessing, inference, and fallback spend the same absolute deadline. The endpoint immediately rejects additional jobs when all worker slots are occupied. A timed-out or cancelled native thread retains its slot until it actually finishes, preventing an unbounded queue of heavy jobs.

Usable partial values remain available when retries can be skipped and the response can finish. Processing metadata distinguishes `budget_exhausted`, `deadline_exceeded`, and `retry_stop_reason`; warnings explain the time limit. A hard API timeout returns `OCR_TIMEOUT`; an upload that consumes admission time returns `UPLOAD_TIMEOUT`. Native Paddle/OpenCV calls cannot safely be interrupted in a thread. They can outlive the response deadline; occupied capacity remains reserved. Response signing/serialization and event-loop scheduling can add small overhead. Enforcing a physical compute kill at precisely 10 seconds would require isolated, restartable worker processes.

## Additional negative-input repair

The actual `two_credentials` probe exposed a separate defect: preprocessing selected the first large card rectangle and discarded the other card before OCR. It now defers cropping when separate plausible card rectangles are visible, preserving the full frame. Geometry alone does not assert multiple identities; OCR-supported titles and field groups still establish ambiguity. The fixed actual probe returned `UNKNOWN`, no populated identity fields, and `MULTIPLE_DOCUMENT_REGIONS` using one OCR pass. Tests verify that a card beside an unrelated blank rectangle remains processable. Explicit unsupported document headers are separately handled by the document-reading audit.

[Input probes](before-after/audit-input-scenarios.json) pass 12/12 after repair, compared with 10/12 initially. They cover JPEG compression, grayscale WebP, EXIF6, dark readable input, severe blur, glare over a name, a cut-off name, blank input, a passport, two cards, corrupt bytes, and unsupported GIF. These are synthetic behavior checks, not twelve accurate identity extractions.

## Reproduction and limits

From the repository root, using the existing local model cache:

```sh
.venv/bin/python backend/scripts/check_performance.py --report /private/tmp/ocr-performance.json
.venv/bin/python backend/scripts/check_audit_scenarios.py --report /private/tmp/ocr-input-probes.json
.venv/bin/python -m pytest backend/tests -q
.venv/bin/ruff check backend/app backend/tests backend/scripts
```

The verified backend suite passed 390 tests; Ruff passed. Deadline-specific tests use injected OCR and clocks to reproduce exhausted admission, slow preprocessing, preserved partials, skipped retries, and upload timeout. The existing API regression checks that a timed-out native worker still blocks new work until completion. Those simulations are separate from real-model latency measurements.

The after report contains input hashes, redacted effective configuration, stage timings, library/hardware metadata, and Python source hashes. The pre-audit report was captured before these hashes were added, with the already uncommitted name-component work present. A full frozen pre-audit source snapshot was not saved; its raw measurements are preserved, but exact replay of that dirty source tree is unavailable. The before/after claim is restricted to the matched cohort. New larger final-only probes must not be presented as an independently held-out comparison.
