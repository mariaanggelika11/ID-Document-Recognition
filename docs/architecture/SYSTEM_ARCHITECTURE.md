# Arsitektur sistem

Fondasi OCR stateless untuk mengurangi entri manual lisensi AS sisi depan. Data hasil pembacaan selalu memerlukan penilaian operator; tidak ada bukti keaslian, status DMV, atau verifikasi pemilik.

```mermaid
flowchart LR
  U[Operator] --> B[Browser: camera/upload and session state]
  B -->|Same-origin request| N[Next.js server proxy]
  N -->|Internal HTTP + API key| F[FastAPI transport]
  F --> V[Bounded image decode and quality]
  V --> P[Contour and perspective preprocessing]
  P --> O[PaddleOCR adapter: CPU default]
  O --> E[Evidence and spatial extractor]
  E --> J[Jurisdiction and profile selection]
  J --> R[Normalization and validation]
  R --> C[Uncalibrated scores and review decision]
  C --> N
```

`frontend/` owns acquisition, preview, accessible review, and JSON export. `backend/app/` owns all normalization and validation; its schemas define the authoritative contract. HMAC-signed result tokens protect original evidence against client tampering during revalidation. `evaluation/` consumes saved authorized predictions offline; it never silently uploads a document. Test adapters are restricted to tests. No database is required or provided.

Security boundary: API key is a service credential kept in the Next process, not end-user login. Local frontend binds loopback. A shared deployment requires an authenticating gateway in front of **all** frontend paths and a private backend network. This product currently provides no tenant roles or credential management.

Inference is synchronous within a bounded worker context, outside FastAPI's event loop. Client cancellation stops waiting but may not interrupt native inference. Capacity remains occupied until the worker exits. Hard resource isolation and guaranteed cancellation require process workers/container supervision before production.

Critical uncertainties: actual state/card-generation coverage, glare/crop heuristics, OCR engine/platform compatibility, score calibration, and mobile camera behavior. They are evaluation concerns, not solved by component count.
