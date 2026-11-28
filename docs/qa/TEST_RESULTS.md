# Hasil pengujian aktual

Halaman ini menyimpan hasil pengujian 24–25 November 2026. Angka suite, perintah bootstrap dan environment core di bawah merupakan riwayat audit. Untuk hasil terbaru gunakan [revisi contoh pengguna](../ocr/USER_EXAMPLE_ACCURACY_REVISION_2026_11_28.md); untuk menjalankan suite sekarang gunakan [README proyek](../../README.md).

**25 November 2026 — hasil ringkas:** frontend build, typecheck dan lint lulus; **16/16 browser tests lulus**. Test baru memastikan field penting/terbaca sama pada UI dan JSON, field/kelompok kosong dan atribut fisik hilang, full signed response tetap dipakai untuk review, serta input tidak menghilang saat edit dikosongkan. Browser nyata tanpa mock pada file Maryland yang sama juga lulus: 11 field penting dalam export, koreksi/provenance/dedupe/reset tetap benar, tanpa error JavaScript. Bukti: [laporan](../ui-ux/compact-results-check.json) dan [screenshot fixture buatan](../ui-ux/compact-results.png). Backend dan model tidak diubah pada perubahan tampilan ini.

**Revisi terkini:** 124 backend + 9 evaluator + 14 browser = **147 automated tests lulus**. Actual OCR pada file Maryland yang sama berubah 5→14 field; authored MD18/18, TX16/16, supplied example15/15 annotated assertions lulus. Alur browser tanpa mock, auto-scan, dedupe, koreksi, diagnostik dan ekspor lulus. Lihat [laporan revisi](../ocr/OCR_REVISION_REPORT.md) untuk detail.

Suite browser14 diulang dengan CI=1 pada server baru3002 dan credential fixture khusus test;14/14 lulus. Aplikasi utama3000 kemudian diuji memakai file sumber yang sama dengan diagnostik default off:15 anotasi lulus/14 field terisi. Server uji terpisah ditutup; aplikasi pengguna pada3000 diganti ke build revisi dan dibiarkan berjalan.

Bukti di bawah adalah baseline sebelum revisi, dipertahankan sebagai riwayat; angka85 tidak menggantikan hasil147 terkini.

Tanggal: 24 November 2026 (Asia/Jakarta). Host macOS arm64, Python 3.11.18, Node 24.18.1. Seluruh hasil berasal dari perintah yang dieksekusi; tidak ada angka akurasi negara bagian yang disimpulkan dari fixture sintetis.

| Perintah / pemeriksaan | Hasil akhir | Batas |
|---|---|---|
| `.venv/bin/python -m pytest -c backend/pyproject.toml backend/tests -q` | **68 passed**, 0 skipped | Unit/API/security dan roundtrip JSON JavaScript; fixture OCR khusus test |
| `.venv/bin/python -m ruff check backend/app backend/tests backend/scripts` | Lulus | Static lint backend |
| `.venv/bin/python backend/scripts/export_openapi.py --check` | Lulus | Kontrak generated cocok dengan kode |
| `python3 -m unittest discover -s evaluation/tests -v` | **8 passed** | Formula, manifest, partition dan sanitasi report; bukan OCR |
| `python3 -m evaluation.evaluate evaluation/fixtures/manifest.json --output /private/tmp/metric-selftest-final.json` | Lulus | Prediksi buatan untuk self-test metrik |
| `npm --prefix frontend run typecheck` | Lulus | TypeScript |
| `npm --prefix frontend run lint` | Lulus | ESLint |
| `npm --prefix frontend run build` | Lulus | Production standalone, setelah patch PostCSS dan origin |
| `PLAYWRIGHT_CHROMIUM_EXECUTABLE='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' npm --prefix frontend run test:e2e` | **9 passed** | Kontrak mock + route origin nyata; kamera video sintetis |
| `npm --prefix frontend audit` | 0 advisori | PostCSS dipatch ke 8.5.33 |
| `pip-audit --path .venv-core/lib/python3.11/site-packages` | 36 paket, 0 advisori dikenal | Snapshot API/core |
| `pip-audit --path .venv/lib/python3.11/site-packages` | 88 paket, 0 advisori dikenal | Final OCR minimal |
| `.bootstrap/bin/uv pip check --python .venv/bin/python --cache-dir .cache/uv` | Lulus | 88 paket kompatibel menurut metadata |
| `PYTHONPYCACHEPREFIX=/private/tmp/clearline-pycache python3 -m compileall -q scripts evaluation` | Lulus | Cache diarahkan ke area writable |

Total automated suite: **85 test lulus** (68 backend + 8 evaluator + 9 browser). Smoke nyata berikut terpisah dan memakai gambar buatan yang sama, bukan tiga sampel independen.

Server pengujian localhost ditutup setelah verifikasi. Jalankan kembali dengan perintah pada README. Compose YAML berhasil di-parse dan binding frontend loopback/backend tanpa public port diperiksa; ini bukan pengganti Docker build/run. Seluruh tautan file dokumentasi lokal diperiksa tanpa tautan putus.

Launcher sederhana juga diuji secara nyata: `CLEARLINE_NO_OPEN=1 npm start` menyalakan kedua layanan dan mencapai healthy; `Start Clearline.command` dijalankan dari `/private/tmp` dengan path proyek berspasi dan menggunakan layanan yang sudah berjalan; Ctrl+C menutup seluruh proses. Binding ulang port 3000/8000 berhasil setelah cleanup. Pembukaan browser otomatis dinonaktifkan hanya selama smoke launcher ini. Syntax check Node/Bash lulus. Ini smoke manual, tidak mengubah jumlah 85 test otomatis.

## Inferensi nyata

Perintah `.venv/bin/python backend/scripts/smoke_ocr.py --image /private/tmp/clearline-synthetic-smoke.png --report docs/qa/actual-ocr-synthetic.json` memakai model-only caches proyek dan host BOS resmi Paddle. Tidak ada dokumen pribadi dikirim ke penyedia inference.

[Artefak engine](actual-ocr-synthetic.json): PaddleOCR 3.7.0, PaddleX 3.7.2, native Paddle 3.0.0, CPU. Detector `PP-OCRv5_mobile_det`, recognizer `en_PP-OCRv4_mobile_rec`. **11 baris OCR**, **10 field terbaca**, termasuk nomor `00012345`, nama, tanggal dan alamat sintetis. Issuer CA dikenali dari header. `requires_review=true`; warnings brightness, contour unconfirmed dan unvalidated layout dipertahankan. Durasi **32.039,5 ms mencakup download/load awal**, bukan steady-state latency. Enam hash file model dicatat pada [MODEL_ARTIFACTS.json](../ai/MODEL_ARTIFACTS.json).

[Artefak stack](local-stack-synthetic.json): `.venv/bin/python scripts/check_local_stack.py --image /private/tmp/clearline-synthetic-smoke.png --report docs/qa/local-stack-synthetic.json` melewati **Next production → FastAPI → PaddleOCR nyata**, lalu signed review melalui proxy. Lulus: 11 baris, license number exact match, correction source user, original OCR dipertahankan, authenticity/DMV false, no-store. Satu pengukuran warm: server **1.620 ms**, client **1.643 ms**. Satu pengukuran bukan p50/p95 atau bukti SLA.

[Browser nyata tanpa mock](live-browser-synthetic.json) juga **lulus**: upload → OCR → edit first name → signed revalidation → unduh dan baca JSON → reset. 11 evidence lines, 10 field, server 1.580,3 ms, tanpa error JavaScript. Raw value, original value dan evidence tetap tersimpan setelah correction; source user/status corrected. [Screenshot](../ui-ux/live-ocr-result.png) memakai label jelas “SYNTHETIC TEST — NOT VALID FOR IDENTIFICATION”.

## Defect yang ditemukan dan diperbaiki

- Wrapper OCR 3.0.3 tidak cocok dengan PaddleX terbaru. Diganti 3.7.0/3.7.2 OCR-core; komponen IE/LLM tidak dipakai serta lima advisori pada empat paket LangChain dihapus. Benturan dua distribusi OpenCV diselesaikan dengan satu paket contrib.
- Core dependencies diperbarui; temuan pytest dan python-dotenv ditutup. PostCSS build tooling juga dipatch. Lihat [security report](../security/SECURITY_TESTING_REPORT.md).
- Standalone Next tidak otomatis membawa `.env.local`; start helper memuatnya server-side. Service key tidak ditemukan dalam bundle browser.
- Origin check semula memakai hostname internal Next sehingga menolak upload sah dari 127.0.0.1. Sekarang memakai Host aktual; regression no-mock memastikan request sah mencapai validasi dan origin palsu tetap 403.
- HMAC semula membedakan representasi angka 120.0 dan 120 setelah roundtrip browser. Canonicalization diperbaiki tanpa menyamakan boolean/angka atau menerima perubahan nilai.
- Regression parser mencakup tanggal ambigu, konflik nilai, kolom berbeda, nomor ber-spasi/leading zeros, issuer dari alamat, nama tanpa bukti dan invalid optional date berulang.
- Assertion awal evaluator diperbaiki agar sesuai denominator yang terdokumentasi; critical visible-field metric terpisah mencegah annotation null menggelembungkan target pilot.

## Batas verifikasi

**0 sampel nyata berizin dan 0 layout resmi tervalidasi.** Measured nationwide accuracy tetap null. Fixture metrik sengaja mengandung kesalahan; latency 100/200/300 ms di fixture adalah input buatan. CER/WER fixture bukan akurasi engine.

Belum diuji: Docker build/run (Docker tidak tersedia), Linux/container native, GPU, kamera mobile fisik, glare/crop benchmark, accessibility audit lengkap, load/stress/fuzz/pentest, hosted GitHub CI, TLS gateway/operator authentication dan operasional produksi. Pekerjaan tersebut tidak dinyatakan lulus atau disamarkan sebagai skipped test.
