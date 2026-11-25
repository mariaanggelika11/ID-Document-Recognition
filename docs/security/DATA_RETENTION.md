# Data retention policy template

Status: development default; organization must approve operational values before production.

| Data | Default handling | Owner / required production decision |
|---|---|---|
| Uploaded image and derived pixels | Request memory only; no application disk/database save | Infrastructure owner checks framework spooling, temp, swap and dumps |
| OCR evidence/result/corrections | Request and browser session memory | Product owner specifies whether any future persistence is justified |
| Downloaded JSON / clipboard | Explicit operator action | Operator and organization manage deletion, sharing and backup |
| Real evaluation samples/predictions | External restricted directory, never committed | Dataset custodian records consent, access and deletion date |
| Synthetic fixtures | Version controlled, visibly fictitious | Engineering owner |
| Model weights | Persistent model-only cache | MLOps owner retains provenance/hash/version |
| Operational logs | Codes/latencies only, no PII | Operations sets shortest necessary duration and validates actual output |

No claim of secure erasure of Python/JavaScript memory is made. Restart/clear browser state after work; disable body logging, core dumps and unnecessary swap in hardened environments. Use encrypted disks and tmpfs for temporary storage where supported. A future retention feature requires an explicit business requirement, threat review and deletion tests, rather than silently adding database writes.
