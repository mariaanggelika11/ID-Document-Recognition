# Test cases

| ID | Kasus | Ekspektasi | Level |
|---|---|---|---|
| T01 | JPEG/PNG/WebP valid dan rotasi EXIF | Decode benar; preview/evidence coordinate cocok | Unit/integration |
| T02 | MIME/bytes salah, corrupt, oversized, pixel bomb | Error aman 4xx; tidak mengirim ke OCR | Security |
| T03 | Blur/dark/contrast/tepi tidak terdeteksi | Guidance konservatif, tanpa jaminan kualitas palsu | Unit/real benchmark |
| T04 | Engine unavailable | 503, tanpa respons sukses statis | Integration |
| T05 | Evidence inline/right/below, duplicate labels | Candidate berdasar posisi; konflik dieskalasi | Unit |
| T06 | 00001234 dan optional null | Leading zero tetap; tak ada atribut rekaan | Unit |
| T07 | DOB ambigu/kalender invalid/expiry inconsistent | Raw terpelihara, invalid/needs review | Unit |
| T08 | State hanya dalam alamat atau kandidat header bersaing | Unresolved, bukan tebakan | Unit |
| T09 | Unknown document / OCR empty | Tidak mengklaim selesai | Integration |
| T10 | Koreksi valid/invalid/clear field | Source user, original/raw/evidence terpelihara, revalidate | Integration/browser |
| T11 | Copy/download/reset/cancel/retry | JSON aktual, sesi bersih, tak ada stale result | Browser |
| T12 | Camera denial/capture/retake/mobile | Fallback dapat dipakai dan stream berhenti | Browser/device |
| T13 | Unauthorized/rate limit/busy/timeout | Status/code konsisten, tanpa detail internal | Security/integration |
| T14 | Metric known fixture/zero samples/leakage | Rumus benar, null tanpa bukti, synthetic/real terpisah | Evaluation unit |
| T15 | Real PaddleOCR smoke sintetis | Teks benar-benar dikenali engine; bukan benchmark desain resmi | Inference |
| T16 | Authorized holdout tiap desain | Exact/critical/full/state/error/review/latency dengan N+CI | Acceptance pilot |

Tidak semua kasus di tabel telah dieksekusi; lihat bukti aktual. Kamera hardware dan audit accessibility tidak boleh dianggap lulus hanya dari build.
