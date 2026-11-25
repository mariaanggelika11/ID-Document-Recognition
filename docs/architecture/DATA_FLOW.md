# Data flow and sequence

```mermaid
sequenceDiagram
 actor Operator
 participant Browser
 participant Next as Next.js proxy
 participant API as FastAPI
 participant OCR as Local OCR worker
 Operator->>Browser: Select/capture front
 Browser->>Browser: Preview in memory
 Browser->>Next: Multipart upload
 Next->>API: Forward with private API key
 API->>API: Bounded validation/decode
 API->>OCR: Image in memory
 OCR-->>API: Text/polygons/scores
 API-->>Next: Fields/evidence/warnings
 Next-->>Browser: no-store response
 Operator->>Browser: Correct values
 Browser->>Next: Result plus corrections
 Next->>API: Revalidate corrections
 API-->>Browser: Provenance and review status via proxy
 Operator->>Browser: Download JSON explicitly
```

Browser memory includes the preview, OCR evidence, original values and edits. Reset/replacement revokes object URLs and clears application state. There is no localStorage/IndexedDB persistence. JavaScript cannot guarantee forensic memory erasure. Downloads and clipboard are explicit user-controlled exports whose retention is outside server control.

The application writes neither images nor OCR responses to a database. Framework multipart parsing, host swap/crash dumps, model libraries, reverse proxy buffers and debug tooling require separate operational controls. Disable body capture and PII telemetry; use ephemeral private temp storage and encrypted disks. Model weights may persist in a cache; identity documents must not be placed there.

Offline evaluation is a separate opt-in data path: operator-controlled authorized images and predictions → local harness → aggregate reports. Reports must not contain raw personal fields. Keep real samples outside Git, public static folders, CI artifacts and this repository.
