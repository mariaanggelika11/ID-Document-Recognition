# Security architecture

Development controls are defined in backend transport and image-decoding modules, Next server routes, and deployment bindings. A secret service API key protects OCR/review APIs. It is distinct from end-user authentication; no RBAC or tenant system is implemented. No key is allowed in `NEXT_PUBLIC_*` variables.

| Boundary | Control | Remaining production work |
|---|---|---|
| Browser → Next | Same-origin proxy, bounded request, no-store response, explicit camera action | TLS/authenticating gateway, CSRF and session review on chosen identity stack |
| Next → FastAPI | Server-held key, private network, configured backend URL | Key rotation/revocation, network policy, service identity |
| Input → decoder | Media/content checks, byte/pixel limits, malformed-image rejection | Fuzzing, native decoder sandbox and patch management |
| Decoder → OCR | Configured concurrency and timeout, no external AI service | Process isolation, hard wall-clock termination, resource load testing |
| Result → UI/export | Escaped React text, explicit export, provenance | Organization export policies and operator authorization |
| Logs/retention | No document-body logging or database storage | Verify host/proxy/APM/crash-dump behavior and data subject procedures |

Configure dependencies and model downloads before processing real identity documents. Disable SDK telemetry or outbound services wherever applicable and verify runtime egress. Model downloads from public hosts concern model weights, not authorization to send documents externally.

Release controls require threat-model review, vulnerability triage with recorded advisories, secret scanning, immutable builds, and validated backups/log retention. This implementation is not a security certification.
