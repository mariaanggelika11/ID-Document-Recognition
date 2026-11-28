# Source dataset and annotation readiness — 28 November 2026

The user confirmed that no authorized original camera/scan folder is currently available. **The real-camera and real-scan benchmarks have not run.** Their accuracy remains null. An official fictitious specimen, a photo of that specimen, and a real person's card are separate populations.

## What exists

The preserved regression suite contains 24 authored image variants from **6 source cards/identities and 6 schematic layouts**. It has 120 printed-value annotations, including 48 name/suffix values; issuer and document type are additional checks. These are generator-authored annotations, not independently human-verified official designs. The two authored Maryland/Texas OCR-regression images remain a separate older suite. The follow-up adds six development-only compound-name cards in three additional schematic layouts (source: `backend/scripts/create_compound_name_fixtures.py`); these are not held-out official designs. Documentation screenshots and the supplied Maryland OCR-token fixture are not raw camera-photo datasets and do not establish independent source-image rights.

Nine additional assistant-authored synthetic transfer probes use six new identities on the known schematic layouts and three new identities/layouts. These were evaluated after the extractor configuration was frozen; their observed failures did not retune that configuration. They are synthetic transfer evidence, not independent human-reviewed real-layout holdout. The current combined inventory therefore has 41 images and 22 source-card groups: 39 synthetic images/21 fictitious groups and the following 2 official-specimen derivatives/1 group.

The private official-specimen registry now adds two images of **one** fictitious California 2025 card: the native raster embedded in the official PDF and a manual crop from the same raster. This is one identified official design, **zero verified official profiles**, zero independent human annotation, and zero real camera/scan identities. The second image is not another source card. The pixels contain a government-published SAMPLE card; no names or characters were generated or replaced. The license's first glyph needs human I/1 adjudication, so its provisional annotation is null/unreadable. No accuracy is published from these provisional labels.

[Inventory and all 51 jurisdiction statuses](dataset-inventory.json) separates `camera_real`, `scan_real`, `official_specimen`, and `synthetic`. Inventory status `limited` indicates available development/synthetic/specimen evidence, not verified population accuracy. Image count, unique image hashes, source-card groups, official designs, and verified profiles are different units.

## Executable registry and gates

- Schema: [dataset.schema.json](../../evaluation/dataset.schema.json).
- Complete authored registry: [robustness.dataset.json](../../evaluation/datasets/robustness.dataset.json).
- Empty real-data registry: [real_pending.dataset.json](../../evaluation/datasets/real_pending.dataset.json).
- Draft collection template: [capture.template.dataset.json](../../evaluation/datasets/capture.template.dataset.json).
- Validator: [dataset.py](../../evaluation/dataset.py), with `load_dataset(path, require_benchmark_ready=True, check_files=True)`.

Every sample records opaque sample/card-group IDs, issuing state, identified or unknown layout, source kind, capture mode/conditions, file path/hash, explicit split, annotation review state, permission evidence, and expected fields/visibility. `expected.fields` follows the existing API names; `expected.issuing_jurisdiction` is separate from the address state. `given_name_field` chooses first-name or whole-given-names semantics before inference. Dates use explicit ISO truth; identifiers remain strings with meaningful leading zeros.

`readable`, `unreadable`, and `not_printed` are distinct per-field states. Unreadable/unprinted fields have null truth. Missing annotations are not automatically treated as unprinted. Overall readability must be annotated before a scored run. Names remain whole unless printed labels provide independent component evidence.

The validator rejects:

- Group reuse across development/validation/test; identical bytes relabeled as another independent card, even in one split; source-path/hash changes.
- A camera photo of a specimen mislabeled as a real identity capture; contradictory capture/source metadata.
- Missing/pending evaluation permission, unreviewed real/specimen annotations, conflicting truth/visibility, or numeric identity-number truth.
- An unseen test layout used in development/validation, including supplied reference manifests; test without a configuration fingerprint or with unresolved layout identity.
- Oracle annotations tied to different image bytes, invalid coordinates/references, or authored OCR tokens masquerading as human-reviewed real-document truth.

Ready evaluation requires human-reviewed annotations for `camera_real`, `scan_real`, and `official_specimen`, with reviewer IDs and review date. Synthetic fixtures may remain explicitly `authored`. AI visual transcription or OCR output is **not** marked human verified. `--draft` validates incomplete collection records but is ineligible for accuracy claims.

Rights are separate booleans: `evaluation_permitted`, `training_permitted`, `redistribution_permitted`. Permission to evaluate never authorizes training or republishing. The official-sample record is evaluation-only and remains private. Nothing in the registry grants legal rights by itself: its reference must point to actual consent/license evidence.

```sh
# Re-create the private pinned official specimen, without synthesizing pixels:
.venv/bin/python -m evaluation.fetch_specimen --download
.venv/bin/python -m evaluation.dataset_inventory \
  --additional-manifest artifacts/private/official-specimens/ca-2025-specimen.dataset.json \
  --additional-manifest artifacts/private/compound-name-development/manifest.json
.venv/bin/python -m evaluation.dataset evaluation/datasets/robustness.dataset.json \
  --report /private/tmp/authored-registry-validation.json
.venv/bin/python -m evaluation.dataset evaluation/datasets/capture.template.dataset.json --draft --skip-files
# Check a future held-out manifest against all tuning records:
.venv/bin/python -m evaluation.dataset datasets/private/test.dataset.json \
  --reference datasets/private/development.dataset.json \
  --reference datasets/private/validation.dataset.json
.venv/bin/python -m unittest evaluation.tests.test_dataset_contract -v
```

Known-layout new-card evaluation requires independently grouped test cards on layouts represented in development. Unseen-layout evaluation requires test layouts absent from both development and validation. These protocols must be assigned before inspecting failures. No current development fixture is relabeled a holdout.

## Source research and rights checks

The search used publisher papers/portals, official government sources, per-file license pages and dataset-publisher metadata. A GitHub utility's MIT license was never used as permission for its downloaded images. No arbitrary real person's license was downloaded.

| Candidate | Suitability and actual action |
|---|---|
| MIDV-500 / MIDV-2019 | The [publisher paper](https://www.computeroptics.ru/KO/PDF/KO43-5/430515.pdf) states source images are public domain/publicly licensed with per-image attribution in its catalog. The original FTP directory timed out; the HTTPS catalog path returned 404. The [downloader archive list](https://github.com/fcakyon/midv500/blob/master/midv500/download_dataset.py) contains 50 names and lists US border-crossing/passport-card/SSN documents, not a US driver-license archive. No individual US-DL image rights or matching subset were established; no data archive downloaded. Useful for general detection, not evidence of US-DL coverage. |
| MIDV-2020 | [Publisher Table 1](https://arxiv.org/pdf/2107.00396) lists Albanian/Spanish/Estonian/Finnish/Slovak IDs and Azerbaijani/Greek/Latvian/Russian/Serbian passports, **no US DL**. Its university portal describes 124 GB mock-document data and an access/license acceptance form. Not a real identity-photo dataset; not downloaded. |
| DLC-2021 | The [publisher article](https://www.mdpi.com/2313-433x/8/7/181) and [primary Zenodo record](https://zenodo.org/records/7467028) explicitly state CC BY-SA 2.5. Primary metadata resolved to record 7467028; `or.zip`18.8 GB and `cg.zip`15.0 GB. Uses MIDV-2020 mock-ups and targets liveness/recapture rather than US-DL extraction. Only small metadata read; no large archive or identity photos downloaded. |
| IDNet | [Researcher Zenodo releases](https://zenodo.org/records/13852207) and [paper](https://arxiv.org/abs/2408.01690) describe synthetic documents, including US state designs. It is a possible **synthetic** training/evaluation supplement, not proof on real photos. Many archives are multiple GB and terms differ across release/mirror presentations; verify a pinned primary release and its image-level provenance before selective download. Not downloaded into this project. |
| California DMV 2025 press specimen | The [official OAG-hosted DMV press-release PDF](https://oag.ca.gov/system/files/media/dmv-press-release-dated-10012025.pdf) was fetched and inspected: 497943 bytes, SHA256 `4d3ca089a4a1b4304f2158d20d7fd3d33df0d9fb41e544f9002179738b909a57`. Source identifies the fictitious card as a sample. The [DMV Ownership policy](https://www.dmv.ca.gov/portal/conditions-of-use/) generally permits copying state-created site information, with third-party-photo/branding exceptions. No specific third-party notice or reproduction ban was found on this sample; private local evaluation only, no training/redistribution. Provisional AI annotation remains unscored pending human review. |
| Stale DMV `dl665.pdf` search result | Important rejected lead: the current fetched bytes are a 60-page motorcycle handbook with an explicit 2016 copyright/reproduction restriction, although a cached search summary describes a specimen brochure. It was **not** used for OCR or converted into a dataset. This confirms why source URLs and broad site policies alone are insufficient; pin bytes and inspect actual asset notices. Generated review previews were removed. |
| Wikimedia California samples | Per-file PD/PD-scan labels exist, but newer file descriptions had inconsistent/vandalized names/dates and some source links were stale. They were not blindly imported as verified official benchmark assets or treated as real-person consent. |

Primary references supporting these checks:

- [MIDV-500 publisher paper](https://www.computeroptics.ru/KO/PDF/KO43-5/430515.pdf).
- [MIDV-2020 publisher paper, Table 1](https://arxiv.org/pdf/2107.00396), [university access portal](https://l3i-share.univ-lr.fr/MIDV2020/midv2020.html).
- [DLC-2021 publisher article](https://www.mdpi.com/2313-433x/8/7/181), [primary Zenodo release](https://zenodo.org/records/7467028).
- [IDNet paper](https://arxiv.org/abs/2408.01690), [researcher Zenodo release](https://zenodo.org/records/13852207).
- [Official DMV sample press release](https://oag.ca.gov/system/files/media/dmv-press-release-dated-10012025.pdf), [DMV Conditions of Use, Ownership](https://www.dmv.ca.gov/portal/conditions-of-use/).
- [Wikimedia per-file rights description for the 2001 sample](https://commons.wikimedia.org/wiki/File:Sample_Californian_driver%27s_license,_2001.jpg); it was not imported merely because the category page says sample.

## Concrete collection request

This is a proposed acquisition plan, not data already acquired or a guarantee of 99% performance. Begin with the layouts implicated by the user's failures (Maryland/Virginia), the newly published California 2025 design, and identified designs represented only schematically in the existing suite. All 51 state/DC statuses remain visible in the inventory.

1. **Known-layout pilot:** 8 independently identified official layout versions × 20 source-card/identity groups = 160 groups. Per layout assign 10 development, 5 validation, 5 known-layout test identities before tuning. Obtain three original camera captures per card (clear; skew/dim/shadow; glare/compression) and one original scan where consent covers it: 480 camera images + 160 scans = 640 images. Annotate readability before inference; badly obscured fields remain represented as such rather than omitted.
2. **Unseen-layout pilot:** 4 other identified layout versions × 20 new groups = 80 groups/320 images using the same four captures. These layout examples cannot be used to author rules or choose thresholds. Mark the currently tuned layouts as exposed even if the person/card is new.
3. **Feature quotas within those 240 groups:** at least 40 compound family names, 30 apostrophe/hyphen/diacritic names, 40 small/fused-label cases, 30 identifiers with leading-zero or O/0/I/1 ambiguity, and 20 printed suffix cases, with overlap allowed. Include vertical under-21 designs and small given-name fields alongside donor/security text. These categories address the observed parser/recognizer gaps; they are not independent extra identities.
4. **Negative/poor-input supplement:** at least 40 inputs covering backs, passports/non-driver cards, multicard scenes, blank/corrupt files, and intentionally unreadable/glare-covered critical fields. Keep them in all-input acceptance/error reports; they cannot inflate positive readable accuracy.
5. **Human review:** two independent reviewers for all five critical slots, adjudication of disagreements, source-image hashes, bounding boxes/transcripts for representative failures, and explicit permission/retention references. Record who actually checked the pixels; do not let OCR approve its own answers.
6. **99% release evidence:** the pilot sizes diagnose errors but cannot validate 99% statewide performance. Reserve a later locked test with at least 400 independent source-card groups in a precisely declared population, after thresholds are selected on separate validation. Even 400 is a best-case starting point: zero independent-card failures gives a lower two-sided 95% binomial bound just above 99%; correlated recaptures, nonzero errors, layout strata, and population shift require more data and appropriate group analysis. Four photos of one card are not four independent identities. Aggregate evidence does not establish 99% separately for all 51 jurisdictions.

No real-data accuracy, real-data improvement, unseen-official-layout generalization rate, or training outcome has been measured yet. The registry, checks, source research and exploratory official sample make those missing runs concrete and prevent synthetic or unverified annotations from silently replacing them.
