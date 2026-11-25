# Threat model

Assets: document image, OCR text, operator corrections, service key, model weights, host resources. Actors: authorized operator, unauthenticated network caller, malicious upload sender, compromised dependency, host administrator. Trust boundaries appear in `docs/architecture/DATA_FLOW.md`.

| Threat | Mitigation in design | Residual risk / validation |
|---|---|---|
| Service key theft from browser | Keep key in server environment; proxy fixed backend paths | Host compromise and environment dumps; inspect compiled client assets |
| Malformed image / decompression bomb | Content decode, bounded bytes/pixels; tests for malformed and oversized payloads | Native decoder vulnerabilities; isolate and patch |
| CPU/memory exhaustion | Limits, rate gate and concurrency bound | Single-process rate limits do not cover replicas; native worker hard cancellation pending |
| Personal-data logging | Safe codes/request IDs, no result or upload logging | Reverse proxy, APM, debug middleware and crash dumps outside app |
| Incorrect OCR accepted as verified identity | Nullable values, review flags, score disclaimer, authenticity/DMV false | Operator misunderstanding; usability validation required |
| OCR document prompt injection | No LLM, no execution of recognized text; escaped React rendering | Future VLM requires separate constrained grounding and injection defenses |
| Tampered correction payload | HMAC over original result, schema, known field names, revalidation | No operator attribution, expiry/replay policy or durable audit record; service-key compromise defeats integrity |
| Cross-tenant access | No persistent sessions/results, local operator mode | Multi-tenancy is not implemented; deploy only behind suitable gateway |
| Model supply-chain compromise | Fixed model names and dependency pins | Record weight hashes/provenance and scan transitive packages before release |
| Clipboard/download disclosure | Explicit export only, no browser persistence | OS clipboard history, downloaded files, backups controlled by operator |

Do not infer protection against fraud, altered cards or a matching DMV record from an OCR match. Red-team and independent review remain future release gates.
