# Address completeness — 28 November 2026

The supplied screenshot prints:

```text
123 ANY STREET
GLEN BURNIE, MD 21062
```

The prior result showed only the street. City/address-state/ZIP already existed in the backend and main JSON/UI schema; populated components were not hidden in Additional details. The original image bytes and API OCR response for that screenshot were not supplied, so its exact detection-versus-parser failure is not asserted.

Changes:

- One display-only **Address** row combines observed components in two lines. Compact JSON retains `street_address`, `address_line_2`, `city`, `state`, and `zip_code`; there is no new backend `full_address` field.
- Missing/invalid essential components produce **Partial address**. Edit details opens all five address inputs when any address exists, allowing missing city/state/ZIP to be corrected. Unrelated empty fields stay hidden.
- User-cleared values do not reappear from raw OCR or issuing jurisdiction. Address state remains independent of the issuer.
- Nearby city/state/ZIP association accepts Unicode city text and state-letter case variants. Existing support for `MD21062` remains.
- If city/state word boundaries are fused, the observed line can be retained as reviewable `address_line_2` with `extraction_method=unparsed_address_line`. It does not guess city/state/ZIP. `RICHMOND23220` must never become `RICHMO`, `ND`, `23220` just because ND is a state code.
- Once manually entered city/state/ZIP are complete, that derived locality line is omitted from the composite display to prevent duplication; ordinary user-entered apartment/unit text remains visible. Original flat JSON/provenance are retained.

Verification:

- Backend/evaluator: **521 pytest checks**,13 subtests passed; Ruff passed.
- Frontend build, lint, typecheck passed; **32 Playwright tests** passed, including6 new address cases. These are contract tests with mocked OCR.
- Actual local OCR: [two authored address probes](followup/address-actual-ocr.json) passed, including full structured locality and preserved ambiguous locality. These are not the original screenshot or real-photo accuracy evidence.
- Actual browser→OCR→address display and signed correction: [2/2 cases](followup/address-real-browser.json) passed without route mocks. The fused case was manually completed through city/state/ZIP inputs and saved without duplicate display.

Pipeline revision: `2026-11-28-address-completeness-1`. Earlier accuracy reports remain historical evidence tied to their recorded source hashes. This change does not establish99% accuracy or guarantee every photographed address is detected.
