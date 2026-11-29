# Local OCR latency audit — 29 November 2026

Most of the observed delay was native text recognition. Increasing network bandwidth alone would not remove it: the local browser proxy previously returned this example in about 3.83 seconds, with only 1.7–2.1 ms spent transferring the response after headers. These are localhost measurements, not measurements of an Internet connection.

## Implemented changes

- The primary recognizer uses a batch of one. On this CPU, grouping six text lines padded short lines to the width of longer lines and increased native recognition work. The alternative recognizer keeps its previous batch of six. Both settings are explicit, independently configurable, validated, and recorded in results/evaluation metadata.
- The faster primary configuration exposed a partial address-spacing case: `TESTCITYOR 97035` was parsed as city plus ZIP, so the existing missing-locality retry did not run. A bounded alternate reading can now recover the city/state boundary from the same observed row. It must conserve every letter, postal digit and nonseparator punctuation, preserve ZIP, and provide strong OCR/geometry evidence. Independent or user-entered cities remain authoritative. Corrections retain the original row and require review; a state is never populated from issuer metadata or a suffix alone.
- Content-hashed Next.js JavaScript/CSS assets use immutable browser caching. HTML, API results, unhashed public files and lookalike paths retain `no-store`. The production browser test verifies that a normal reload transfers zero bytes for the tested cached script while retaining security headers.
- `npm start` warms the persistent OCR worker through authenticated readiness before opening the browser. This moves model loading into startup; it does not remove that cost or analyze a photograph automatically. The request has a bounded timeout and participates in launcher cancellation without exposing the API key.

The upload pixels, model identities, primary detection thresholds, OCR attempt limit and total processing budget remain unchanged. JSON responses through Next.js already used gzip before this change. The example upload is 123,436 bytes; its approximately 156 KB JSON is approximately 85 KB on the wire. That existing compression is not counted as a new improvement.

## Actual inference regression

Frozen baseline source: `f44677afeb252f0f43062a043b20957f194667b9406e9cd141d8f5d126fcf5ee`.

Final source: `062536ca0932649b92dfc834f1b72c68f2f5fa49d42bb7972a3529ea11920236`.

| Main development cohort, same 45 image bytes | Before | After |
| --- | ---: | ---: |
| Service latency p50 | 2,447.12 ms | 1,666.27 ms |
| Service latency p95 | 5,941.93 ms | 4,245.50 ms |
| Canonical printed fields correct | 375/377 | 375/377 |
| Complete documents including address | 38/45 | 38/45 |

The median improved by about 32% and p95 by about 29%. These are observations from sequential local runs, not a device-independent speed guarantee. The model batch configuration intentionally changed, so the coverage report does not label the configurations identical.

For the unchanged Maryland example, the median of two warm proxy requests fell from 3,830.69 ms to 3,219.74 ms, about 16% faster. Field values, raw OCR values and review statuses match the baseline in all four final direct/proxy requests. Two actual browser analyses displayed their results in 3,248 and 3,282 ms, with no propagation, crop-dimension or signed-review verification failure. Those two runs do not establish a population latency percentile or annotation-based accuracy.

The separate three-image attribute development cohort retains 58/58 correct printed fields and 3/3 complete documents. All predicted field values in the main cohort match the baseline, including fields outside the scoring contract. These reused synthetic development fixtures are regression evidence, not an independent accuracy holdout or proof of all-state real-photo support. There are still no authorized, human-reviewed real photographs/scans in this benchmark and no validated state designs.

## Experiments rejected

Changing CPU threads alone did not improve the example materially. Recognition batches of 16 and 32 were slower and changed readings. Applying batch one to both recognizers initially lost city/state values in six development images (375/377 to 363/377 correct fields); that candidate was rejected. The retained configuration keeps the alternative batch at six and adds the guarded spacing retry. No rejected output is counted as current coverage.

## Evidence and verification

Private timing, native stage profiles, frozen source snapshots, original API outputs, exact input hashes and paired comparisons remain under `artifacts/private/latency-audit/`. The sanitized measurement summary is [latency-audit.json](followup/latency-audit.json). No source photograph, API key, review token or personal field value is included in public reports.

Coverage can be reproduced with the command in [the coverage README](../coverage/README.md), using the final evidence binding and actual configuration. The generated matrix retains 48 current synthetic images, zero rejected records and zero validated jurisdictions.

Verification: 928 Python tests plus 25 subtests; 40 production browser tests including cache/security checks; formatting, lint, type checking, OpenAPI compatibility and production build checks. The live browser timing probe additionally checks actual OCR-to-rendered output, crops and signed review without mocking inference. Detailed measured HTTP/browser results are recorded in the sanitized summary.
