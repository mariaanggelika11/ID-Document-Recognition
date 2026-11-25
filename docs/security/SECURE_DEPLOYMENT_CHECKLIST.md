# Secure deployment gate

- [ ] TLS and end-user authentication cover every frontend route and API route.
- [ ] Backend is private; service key is randomly generated, server-only and rotated.
- [ ] Tenant/user permissions, abuse policy and role enforcement are defined for the intended audience.
- [ ] No document body, OCR fields or secret appears in access logs, APM, traces or error telemetry.
- [ ] Upload size, pixel, timeout, concurrency and ingress rate limits are tested under load.
- [ ] Model weights are pre-provisioned with recorded hashes; dependency/advisory scan triaged.
- [ ] Run as non-root with resource limits and ephemeral private temp storage.
- [ ] Authorized real samples demonstrate each advertised layout's accuracy and review behavior.
- [ ] Privacy notice, retention, deletion, incident response and legal review are approved.
- [ ] Restore/rollback and graceful drain have been rehearsed.

Unchecked items are release blockers for shared production deployment, not evidence that the development application is unusable locally. See `docs/qa/TEST_RESULTS.md` for genuinely executed checks.
