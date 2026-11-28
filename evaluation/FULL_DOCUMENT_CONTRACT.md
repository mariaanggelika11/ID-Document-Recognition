# Address-inclusive evaluation

`evaluation.metrics` retains historical extraction and identity-five results.
`evaluation.full_scope` adds a separate, declared complete-document target. Correct
names with a wrong street, unit, city, address state or ZIP fail that target.
The printed-field aggregate excludes issuer classification; issuer has a separate
per-field metric and is required for complete-document success.

Each scored source row declares its contract before inference:

```json
{
  "given_name_field": "given_names",
  "full_document_contract": {
    "required_fields": [
      "license_number", "$given_name", "last_name", "date_of_birth",
      "issuing_jurisdiction", "street_address", "city", "state", "zip_code",
      "expiration_date"
    ],
    "evaluation_mode": "FRONT_ONLY",
    "all_readable_fields_required": true,
    "forbid_unprinted_values": true
  }
}
```

`required_fields` must include identity five and the four address components.
Every supported field explicitly annotated readable is also required, including
unit, issue date, suffix, class and other optional printed details. Known
`not_printed` fields must be absent. An unknown required annotation cannot earn
success. A full-name-only reference may leave `$given_name` unresolved only when
both first/given slots are explicitly `out_of_scope` with reasons; such a row
remains incomplete and fails the complete-document target.

`expected.fields` contains exact canonical strings. Numbers remain strings,
including leading zeros and ZIP+4. `expected.transcriptions` optionally contains
the exact text printed on the source, including printed date formatting.
`field_visibility` distinguishes `readable`, `not_printed`, `unreadable`, `cropped`
and `out_of_scope`; the last two require `visibility_reasons`. Unsupported or
unreviewed references do not become ground truth. Real images and official
specimens still require human-verified annotations and evaluation permission.

Three comparisons stay separate:

- Canonical exact: exact API value versus exact canonical reference.
- Strict transcription: exact `raw_value` versus an explicitly supplied printed
  transcription. A missing readable output is a failure and contributes full
  deletion CER/WER. A present value without raw schema text, or an absent reference
  transcription, is explicitly unscorable and reported.
- Conservative normalized: NFC/whitespace folding, state-code case and
  unambiguous MM/DD/YYYY date conversion. This preserves name case, accents,
  punctuation, identifier leading zeros and ZIP+4 separators.

Strict transcription CER/WER also reports its reference character/word counts.
No normalization turns a missing value into a correct value. Unknown,
out-of-scope, unreadable and cropped nulls never contribute field accuracy credit.
Readable-positive rows remain in complete-document denominators even if their
contract or required truth is incomplete; completeness counts expose that gap.

Automatic accuracy, precision and coverage are different results. Automatic
accuracy counts only correct complete documents accepted without review.
Precision divides proven correct accepted outputs by all accepted outputs,
including unproven/negative inputs. Coverage divides accepted readable positives
by all readable positives. Field-level review, recapture and explicit timeouts
prevent automatic acceptance. Review strings may still be canonically correct.
Wrong emitted values, missing readable values, reciprocal proven swaps,
unprinted hallucinations, wrong accepted documents and accepted documents with
incomplete truth have separate counts. Guessing cannot be inferred from an OCR
error; only explicitly available grounding metadata can establish missing evidence.

Sources remain separate: `camera_real`, `scan_real`, `official_specimen`, and
`synthetic`. Reports also split issuer, layout, document type, condition, split
and front/back evaluation mode. A front-only contract fails if a prediction
explicitly declares back/barcode assistance. Current application OCR has no
barcode assistance; front-with-back assistance is not measured. Repeated capture
intervals resample whole card/subject groups and do not count photos as independent
identities. Small or degenerate samples cannot establish a 99% release claim.

The existing diagnostic runner adds `partitions[SOURCE].full_scope` while keeping
historical `actual_ocr` keys. It calls the recognition service directly in process;
native calls may overrun its cooperative retry deadline. These latencies do not
measure the API process termination boundary.

```sh
.venv/bin/python -m evaluation.prepare_full_scope_robustness \
  --output artifacts/private/state-audit/robustness-full-scope.dataset.json

.venv/bin/python -m evaluation.diagnose \
  artifacts/private/state-audit/robustness-full-scope.dataset.json \
  --app-root backend --output-dir artifacts/private/state-audit/run \
  --report docs/ocr/state-audit-run.json

.venv/bin/python -m evaluation.full_scope \
  artifacts/private/state-audit/robustness-full-scope.dataset.json \
  --records artifacts/private/state-audit/run/current/records.json \
  --output docs/ocr/state-audit-full-scope.json

.venv/bin/python -m evaluation.compare_full_scope \
  artifacts/private/state-audit/robustness-full-scope.dataset.json \
  --baseline-records artifacts/private/state-audit/run/baseline/records.json \
  --current-records artifacts/private/state-audit/run/current/records.json \
  --output docs/ocr/state-audit-paired-full-scope.json
```

The preparation helper reads the renderer's literal AST, without importing it or
reading predictions. It annotates the same 24 old development images: 216 printed
API-field values plus 24 issuer labels. It creates no new independent observations
or official state designs. Full-name-only component semantics remain unannotated.

Saved-run rescoring rejects changed manifest hashes, changed source image hashes,
duplicate/missing run IDs, exploratory predictions and human corrections. Oracle
text and manual crops never enter actual full-image accuracy. Do not apply new
annotations to old predictions and call that a predeclared evaluation; freeze the
expanded manifest first and rerun the frozen source against it.
The paired comparison helper additionally requires identical input IDs in both
runs and emits aggregate changes plus improved/regressed complete-document counts.
An assisted result evaluated under a front-only contract earns no canonical,
normalized or strict per-field matches; its transcription CER/WER is unscorable.

Independent-holdout evidence additionally needs an explicit `holdout_use` role,
zero prior evaluations, no results/layout tuning and a frozen configuration/run
record. Missing history is unknown. Known reused development/transfer images are
historical regression. These declarations document use; they cannot independently
verify undisclosed prior exposure. A later tuning pass makes any prior holdout
historical evidence.

Python callers use `summarize_full_scope([(registry_sample, actual_prediction)])`.
`assess_full_document` provides value-free per-document failure information for
private diagnostics. Public aggregates never include field values or source text.
