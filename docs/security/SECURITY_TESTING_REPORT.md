# Security testing evidence — 24 November 2026

Snapshot historis: jumlah test, environment core dan hasil pemindaian di bawah berlaku pada audit bertanggal tersebut. Hasil ini bukan pemindaian dependency terkini. Untuk lingkungan aktif dan laporan revisi terbaru, lihat [indeks dokumentasi](../README.md).

Revisi OCR berikutnya mempertahankan dependency pins dan menambah diagnostics opt-in: test membuktikan default off, service auth wajib, APP_ENV=production selalu menolak trace, dan response no-store. Suite backend terkini 124 test lulus; snapshot pemindaian package di bawah tetap merujuk paket yang tidak berubah. Full trace/user image asli tidak disalin ke Git; report hanya memakai nilai contoh fiktif dan screenshot fixture yang dibuat sendiri.

Environment OCR Python 3.11.18: 68 backend tests lulus pada pin final, termasuk autentikasi, missing-key fail closed, malformed/oversized/pixel-bomb inputs, MIME mismatch, rate limit, timeout yang mempertahankan slot worker, CORS preflight, sanitasi error, HMAC tampering, NaN dan Unicode signature handling, serta roundtrip JSON JavaScript nyata. Ruff bersih; generated OpenAPI sesuai kode.

Pemindaian `pip-audit --path .venv-core/lib/python3.11/site-packages` pada environment core mengaudit **36 paket**, tanpa skipped package, dan tidak menemukan advisori yang dikenal. Artefak: `dependency-audit-core.json`. Pemindaian environment OCR minimal akhir mengaudit **88 paket**, tanpa temuan advisori yang dikenal; artefak `dependency-audit-ocr.json`. Audit frontend akhir melalui `npm audit` tidak menemukan advisori setelah patch PostCSS.

Temuan awal yang diperbaiki:

| Paket | Temuan | Pin akhir |
|---|---|---|
| pytest 8.3.5 | PYSEC-2026-1845 / CVE-2025-71176, temporary directory behavior | 9.2.0 |
| python-dotenv 1.1.0 | PYSEC-2026-2270 / CVE-2026-28684, symlink rewrite behavior | 1.2.4 |

FastAPI, Starlette, multipart parser, Pillow, Pydantic dan Uvicorn juga diperbarui dari baseline lama ke pin yang diverifikasi sebelum final transport tests. Pemindaian requirements pertama melalui bootstrap Python bawaan 3.9 gagal karena NumPy membutuhkan interpreter lebih baru; pemeriksaan akhir memakai metadata environment Python 3.11 yang benar, bukan menafsirkan kegagalan resolver sebagai hasil bersih.

Instalasi awal OCR 3.0.3 menarik PaddleX terbaru tanpa batas atas serta komponen IE/LLM yang tidak digunakan. Ini menyebabkan constructor mismatch dan lima advisori pada empat paket LangChain. Final menggunakan OCR 3.7.0 + PaddleX 3.7.2 `ocr-core`; 54 paket yang tidak dibutuhkan dihapus dan dua paket OpenCV yang berbenturan diganti satu paket contrib. Native Paddle 3.0.0 diuji melalui inferensi CPU nyata, bukan diasumsikan kompatibel. Lock final dan hash enam file model disimpan.

Batas: bukan pentest, bukan audit kepatuhan, bukan bukti decoder bebas kerentanan. Belum menguji load multi-replica, fuzzing native, autentikasi operator, kebijakan tenant, proxy/APM produksi, GPU atau hard termination proses inference. Kamera/perangkat nyata dan browser exports tetap memerlukan penilaian operasional.
