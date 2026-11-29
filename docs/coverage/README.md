# Reproducing jurisdiction coverage

The generated matrix separates registration, a generic implementation, actual image tests, and validation. All 51 registry entries are required; WA and DC are checked separately. No score automatically grants state validation.

Run from the repository root after the app source and result files have been frozen:

```sh
.venv/bin/python -m evaluation.coverage_matrix \
  --evidence artifacts/private/maryland-row-fallback/coverage-evidence-final.json \
  --output-dir docs/coverage \
  --public-manifest docs/data/jurisdiction-dataset-manifest.json
```

The private evidence JSON binds source manifests and persisted diagnostic results:

```json
{
  "manifests": ["relative/path/to/source.dataset.json"],
  "current_configuration": {
    "device": "cpu",
    "detection_model": "PP-OCRv5_mobile_det",
    "recognition_model": "en_PP-OCRv4_mobile_rec"
  },
  "runs": [
    {
      "label": "baseline",
      "role": "baseline",
      "manifest": "relative/path/to/source.dataset.json",
      "results_dir": "relative/path/to/baseline",
      "source_root": "relative/path/to/frozen/backend"
    },
    {
      "label": "current",
      "role": "current",
      "manifest": "relative/path/to/source.dataset.json",
      "results_dir": "relative/path/to/current"
    }
  ]
}
```

Paths resolve relative to this evidence JSON. The configuration object, if supplied, must equal the complete recorded configuration, including retry and time budgets; the abbreviated example is not the application's full current configuration. Each result directory must contain the `records.json` and `summary.json` produced by `evaluation.diagnose`. The roles are `current`, `baseline`, `historical`, `candidate`, and `exploratory`.

Current accuracy requires all of the following:

- The current backend app/profile fingerprint matches the persisted run and did not change during inference or report generation.
- The exact manifest, source image bytes, per-record image hash and summary input hashes agree.
- Inference is explicitly unmocked. Oracle, diagnostic text/geometry, manual corrections and candidate configurations cannot become production OCR success.
- Evaluation rights are approved, the image hash is frozen, and visibility/readability were annotated. Real captures and official specimens require a dated human review; reproducibly authored synthetic references are kept separate.
- The address-inclusive scorer determines document completeness from its predeclared contract. A legacy five-slot identity score cannot become full-document success.

`current_metrics_by_source_kind` is explicitly `FRONT_ONLY`. The companion `current_metrics_by_evaluation_mode` keeps `FRONT_WITH_BACK_ASSISTANCE` separate, including when the same front image is evaluated in both modes. Source image counts deduplicate pixels; inference result counts can contain one evaluation per mode. The table labels any assisted metrics explicitly.

Each run can supply a `cohort` label; otherwise its dataset ID is used. `cohort_comparisons` separates paired regression and unpaired supplemental cohorts. A paired comparison requires identical manifest hashes, input image/mode sets, and recorded model/retry/budget configuration. Adding new optional-field fixtures cannot be attributed to baseline improvement. The overall current aggregate is a declared convenience cohort, with its component cohorts exposed separately.

Layout orientation is derived report metadata from hash-bound renderer dimensions, separately from capture rotation/perspective. The published CA specimen's horizontal layout comes from the source card image, not the surrounding PDF/page aspect ratio. Unknown legacy Maryland authorship leaves orientation unknown. This metadata does not alter frozen manifests, identity annotations or OCR input.

Repeated runs of the same image use the **last explicitly bound matching current run**, never whichever result scores best. Earlier results remain traceable as superseded/historical evidence. Changing model configurations should use a separate candidate role; differing current configurations raise a visible warning.

`--metadata-only` lists unavailable-image metadata without scoring it. It must not be used to claim current tested coverage. Source-kind partitions remain distinct: `camera_real`, `scan_real`, `official_specimen`, and `synthetic`. Augmentations and crops remain in their original card group. Identical image bytes are deduplicated across manifests; all files from one identity are not independent cards.

Generated files:

- `jurisdiction-matrix.md` and `.csv`: 51 state rows with the requested accuracy, latency, status and evidence gaps.
- `jurisdiction-matrix.json`: complete counts, per-field metrics, source/configuration hashes, exact actual-result references, current/historical separation and rejected evidence.
- `jurisdiction-cells.csv`: observed state × documented design × document kind × condition × source-kind cells. Unrepresented states retain an explicit empty cell.
- `jurisdiction-gaps.csv`: missing real data, review and photo conditions for each state.
- `docs/data/jurisdiction-dataset-manifest.json`: sanitized sample IDs, source categories, image/manifest hashes, card-group hash aliases, permission/review flags and readable field names. It contains no expected values, private image paths or image copies.

An authored layout ID is never promoted to an official design/version. `evaluation/jurisdiction-reference-evidence.json` records sources and access dates. One California specimen design does not establish all circulating California designs, and its unreviewed labels remain unscored. The 2025 and October 2026 AAMVA standards inform generic label handling, but provide no evidence of adoption by every state or every still-circulating card. Standard references add no official design, tested-card or validation count. There are no authorized real photos/scans available in this audit.

Tests:

```sh
.venv/bin/python -m unittest evaluation.tests.test_coverage_matrix
```
