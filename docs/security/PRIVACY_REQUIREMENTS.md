# Privacy impact checklist

Purpose: operator-authorized transcription of physical US driver's-license fronts. Minimize data to fields visibly present; do not derive personal attributes from the portrait or name. No face recognition, biometric template, DMV query or data resale.

- [ ] Business owner records purpose, lawful basis/notice and permitted downstream uses.
- [ ] Obtain appropriate authorization for each real evaluation sample and document its source/license.
- [ ] Identify state privacy laws, sector rules, controller/processor roles and vendor agreements for the actual deployment.
- [ ] Assess DPPA applicability with counsel based on the source and use of motor-vehicle-record information; it is not assumed to apply identically to every user-supplied image.
- [ ] Define access, correction, deletion, breach-response and data-subject procedures before shared deployment.
- [ ] Inspect reverse-proxy buffering, logs, APM, system temp, swap, browser exports and backups.
- [ ] Verify outbound model/runtime traffic using synthetic inputs before handling real PII.
- [ ] Record retention owner and deletion verification.

NIST [SP 800-63A-4](https://pages.nist.gov/800-63-4/sp800-63a.html) distinguishes evidence validation, attribute validation and identity verification. This OCR pipeline does not perform those identity-proofing steps. Relevant primary law reference: [18 USC 2721](https://uscode.house.gov/us/usc/119-136/t18/s2721/). State-specific assessment may include the [California privacy statute](https://www.cppa.ca.gov/pdf/20260101_ccpa_statute.pdf) when its applicability criteria are met. Driver-license numbers fall within its sensitive-personal-information definition, but applicability and operational duties still require review of the actual business context. References reviewed 24 November 2026; no compliance or legal certification is claimed.
