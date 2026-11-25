# API design

Authoritative typed schema: `backend/app/schemas/models.py` (or generated `/openapi.json`); transport summary: `backend/CONTRACT.md`. Capture the actual OpenAPI document after dependencies are installed. Browser-facing routes proxy server-side credentials and return no-store responses.

| Endpoint | Purpose |
|---|---|
| GET `/api/health` | Process liveness; not model readiness |
| GET `/api/ready` | Actual OCR adapter readiness |
| GET `/api/v1/capabilities` | Available pipeline, known limitations |
| GET `/api/v1/jurisdictions` | Registry and evidence-based support metadata |
| POST `/api/v1/ocr/driver-license/front` | Multipart `file`; real inference |
| POST `/api/ocr/front` | Compatibility alias |
| POST `/api/v1/ocr/review` | Stateless `{result,corrections}` validation |

Contract distinguishes raw OCR values, normalized values, source `ocr`/`user`, evidence references, field statuses, OCR confidence, association score and overall review. Missing values use JSON null. A server HMAC `review_token` signs original result content; submit the complete returned result unchanged plus the separate corrections map. Evidence tampering is rejected, and each review returns a fresh signature. This signature protects integrity within this service; it does not establish identity or document authenticity. No durable audit trail, expiration policy or operator identity attestation is implied. Rotating the service key invalidates previous tokens.

The workspace's JSON tab, Copy JSON and Download JSON use a compact presentation containing only populated important fields (or raw essential text that still needs review). Empty fields and physical attributes are omitted. Per-field value/status/source and relevant raw/original values remain available. The full signed API response stays in session memory for revalidation; compact exports omit review_token, diagnostics, image/evidence and dangling evidence_ids and cannot be submitted as signed review results. This presentation does not change the backend contract.

Use 401 for absent/invalid service credentials, 413 for oversized input, 415 for unsupported media, 422 for malformed/invalid image or review payload, 429 for rate limiting, 503 for unavailable model/capacity, and 504 for inference timeout. Error bodies expose stable codes and actionable messages, not tracebacks or recognized data. Exact implementation responses and request validation are covered by transport tests.
