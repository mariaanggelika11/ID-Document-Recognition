# Laporan engineering — Clearline

Tanggal: 24 November 2026 (Asia/Jakarta). Produk dibangun dari workspace kosong; tidak ada source aplikasi lama yang ditimpa. [Audit awal](REPOSITORY_AUDIT.md) menjelaskan batas pemeriksaan referensi AUTOID dan MiniAiLive.

Laporan ini menyimpan kondisi audit awal. Untuk implementasi, metrik dan batasan terbaru, gunakan [indeks dokumentasi](README.md); instruksi lingkungan aktif ada pada [setup lokal](operations/LOCAL_SETUP.md).

## A. Analisis bisnis

Clearline mengurangi pengetikan manual informasi lisensi mengemudi AS sisi depan dengan OCR lokal dan review operator. Alur utama: capture/upload → preview → scan nyata → pemeriksaan kualitas/ekstraksi → review field dan bukti teks → koreksi tervalidasi → ekspor JSON. Prioritas produk adalah akurasi, reliability, keamanan dan usability sebelum billing atau administrasi komersial.

Scope mencakup JPEG/PNG/WebP sisi depan fisik, field yang terlihat, normalisasi aman dan integrasi REST. Barcode belakang, selfie/face matching, DMV records, keaslian, anti-fraud, paspor, non-driver ID dan mobile license bukan kemampuan produk ini. Semua kebutuhan, aturan dan acceptance criteria ada pada 10 dokumen [business](business/BRD.md), termasuk [traceability](business/REQUIREMENTS_TRACEABILITY.md).

## B. Arsitektur teknis

Frontend: Next.js App Router 16.4.6, React 19.3.1, TypeScript dan Tailwind. Backend: Python 3.11, FastAPI/Pydantic, Pillow/OpenCV dan adapter PaddleOCR lokal. Proxy Next menyimpan service key di server; browser tidak menerima key. Pipeline inference berjalan pada worker thread dengan kapasitas terbatas, terpisah dari event loop API. Tidak ada database atau penyimpanan dokumen permanen default.

Endpoint tersedia: health, readiness yang benar-benar memuat engine, capabilities, registry, OCR front versi v1, alias kompatibilitas `/api/ocr/front`, serta review stateless. [OpenAPI](../backend/openapi.json) dihasilkan dari kode dan diperiksa otomatis. [Diagram dan keputusan](architecture/SYSTEM_ARCHITECTURE.md) merinci komponen, sequence, deployment, data lifecycle dan tradeoff.

## C. Implementasi aktual

Selesai dalam source: drag/drop/upload; kamera atas tindakan pengguna; preview/replace/remove/retake; zoom/rotasi; pending/cancel/error recovery; overlay OCR asli; grouped editable fields; issuer terpisah dari address state; revalidasi corrections; provenance OCR/user; copy/download JSON; reset; layout responsif dan semantic accessibility dasar.

Backend menyediakan decode berdasarkan konten, byte/pixel limits, EXIF correction, pengukuran blur/brightness/contrast/resolusi, contour/perspective heuristik, mapping polygon kembali ke gambar input, OCR adapter, ekstraksi label dan tetangga spasial, classifier issuer berbobot header, registry 51 yurisdiksi, profile loader, validasi format/cross-field, review rules dan HMAC review token. Tidak ada hardcoded respons sukses pada alur produksi.

Parsial: deteksi kontur dan kualitas merupakan heuristik belum terkalibrasi; rotasi otomatis dibatasi EXIF, dengan rotasi manual tersedia. Profile architecture mendukung versi, tetapi belum memiliki profil desain negara bagian tervalidasi. Banyak field tambahan hanya dibaca bila ada label yang dapat diasosiasikan; detektor REAL ID star belum dibuat. Kamera perangkat nyata dan audit aksesibilitas menyeluruh belum dilakukan.

Belum diimplementasikan: login operator/RBAC/tenant, lifecycle API key, job queue dengan hard cancellation, GPU image, model layout terlatih, deployment produksi, database, billing atau benchmark real-state. Fitur tersebut tidak diklaim tersedia.

File penting: `frontend/components/ocr-workspace.tsx`, `frontend/lib/backend.ts`, `backend/app/main.py`, `backend/app/services/recognition.py`, `backend/app/ocr/engine.py`, `backend/app/extraction/spatial.py`, `backend/app/validation/rules.py`, `backend/profiles/generic/front-v1.yaml`, `evaluation/`, `compose.yaml`, dan `.github/workflows/ci.yml`.

## D. Kemampuan AI dan cakupan

Engine menjalankan model lokal; tidak ada pemanggilan MiniAiLive atau external LLM/VLM inference. State classifier mengutamakan header dan confidence, menolak alamat sebagai satu-satunya bukti penerbit. Nilai bertentangan, tanggal ambigu, field hilang dan dokumen tak dikenali dipertahankan sebagai unresolved/review. Nomor lisensi tetap string dengan leading zeros. Full name tidak dikarang dari bagian nama tanpa bukti tersendiri.

Inferensi CPU nyata menggunakan PaddleOCR 3.7.0 / PaddleX 3.7.2 / Paddle 3.0.0 berhasil membaca 11 baris dan 10 field pada satu label sheet sintetis. Model dan hash bobot tercatat. Jalur production Next → FastAPI → engine serta alur browser tanpa mock untuk koreksi, signed revalidation, download JSON dan reset telah lulus. Satu pengukuran warm sekitar 1,6 detik bukan benchmark lintas layout atau SLA.

Registry berisi 50 states + D.C., tetapi **0 desain resmi tervalidasi dan 0 sampel nyata berizin**. [Matriks cakupan](ai/JURISDICTION_COVERAGE.md) menyimpan angka unknown sebagai null, bukan akurasi 0% atau 100%. Skor OCR/asosiasi belum merupakan probabilitas kebenaran field. Semua layout generic tetap membutuhkan review.

Evaluator menyediakan CER/WER, exact match field/critical visible/document, klasifikasi issuer/document type, missing detection, incorrect-value acceptance, review rate, latency, resource metadata dan diagnostic calibration. Wilson intervals dan counts dilaporkan bila relevan; partisi synthetic/authorized_real terpisah. Fixture metrik buatan menguji rumus dan tidak dipakai sebagai hasil akurasi model.

## E. Pengujian dan perbaikan

124 test backend, 9 test evaluator dan 14 test browser lulus: **147 test otomatis**. Ruff backend bersih, OpenAPI sesuai implementasi, typecheck/lint/build frontend lulus. Smoke engine, HTTP stack, dan browser nyata tanpa mock juga lulus secara terpisah. Bukti dan batas masing-masing ada pada [TEST_RESULTS](qa/TEST_RESULTS.md).

Perbaikan yang diuji meliputi: tanggal numerik ambigu; nomor lisensi ber-spasi yang terpotong; konflik nilai berulang; peminjaman nilai melewati label kolom lain; issuer dari alamat; confidence issuer rendah; full name tanpa bukti; optional invalid date yang kehilangan warning saat review berulang; tampering hasil; NaN/non-ASCII signature; CORS preflight; dan timeout yang semula berisiko membebaskan slot sebelum native thread berhenti.

Pengujian tidak membuktikan akurasi nyata lintas negara bagian, ketahanan glare/crop, performance target, WCAG compliance atau production security. Docker tidak tersedia pada host ini, sehingga build/run container belum dinyatakan lulus.

## F. Keamanan dan privasi

Kontrol: service-key auth fail closed, key server-side, safe errors tanpa PII, no-store, header keamanan browser, validasi media/ukuran/pixel, batas request/rate/concurrency, deadline upload/inference, HMAC provenance dan tidak ada database dokumen default. [Core dependency audit](security/dependency-audit-core.json) memeriksa 36 paket; [audit OCR penuh](security/dependency-audit-ocr.json) memeriksa 88 paket. Keduanya tidak menemukan advisori yang dikenal setelah perbaikan.

Kesenjangan: service key tidak menggantikan autentikasi operator; rate limiter per proses, cancellation tidak mematikan native thread; multipart temp/spooling, swap, crash dumps, proxy/APM dan clipboard/download memerlukan kontrol host. HMAC bukan identitas operator, audit trail persisten atau verifikasi dokumen. Tidak ada klaim kepatuhan hukum atau sertifikasi. [Threat model](security/THREAT_MODEL.md), [privacy checklist](security/PRIVACY_REQUIREMENTS.md), [retention template](security/DATA_RETENTION.md), dan [release gates](security/SECURE_DEPLOYMENT_CHECKLIST.md) menjelaskan pekerjaan produksi.

Tidak ada deployment publik. Compose mengikat frontend pada loopback dan tidak membuka port backend. Akses bersama memerlukan gateway HTTPS berautentikasi dan host Python/native inference yang sesuai.

## G. Cara menjalankan

Perintah instalasi, backend, frontend dan Docker tersedia pada [README](../README.md). Konfigurasi rahasia lokal telah dihasilkan tanpa dicetak, dengan izin file 0600, dan diabaikan Git. Pada audit awal, `.venv/` memakai Python 3.11 mandiri dan `.venv-core/` dipakai untuk test ringan; environment terpisah tersebut tidak diperlukan untuk menjalankan aplikasi atau suite saat ini.

```sh
# Terminal 1, dari root proyek
.venv/bin/python -m uvicorn app.main:app --app-dir backend --env-file backend/.env --host 127.0.0.1 --port 8000 --no-access-log

# Terminal 2
npm --prefix frontend run dev
```

API langsung, model cache, browser tests dan evaluasi dataset berizin mempunyai perintah lengkap pada [LOCAL_SETUP](operations/LOCAL_SETUP.md). CI ringan menggunakan fixture engine khusus test dan tidak mengunduh bobot untuk setiap commit. CI belum dijalankan pada layanan GitHub; command lokal dijalankan sesuai laporan QA.

## H. Prioritas berikutnya

1. Kumpulkan dataset berizin dan anotasi terpisah per desain/generasi/orientasi; pilih pilot berdasarkan ketersediaan data, bukan asumsi ukuran state.
2. Jalankan benchmark real capture, critical-field false acceptance, manual-review rate dan latency; usulan target 99% belum merupakan hasil tercapai.
3. Bangun profil layout terverifikasi, lakukan evaluasi held-out dan kalibrasi threshold/review; pertimbangkan model layout hanya bila ada peningkatan terukur.
4. Uji kamera pada mobile nyata, text contrast, keyboard/screen reader dan kontrol ekspor operator.
5. Validasi Docker/Linux, pre-provision model hashes, resource/load limits, gateway auth/TLS, secrets rotation dan privacy operations sebelum akses bersama.
6. Setelah reliability pilot terbukti, rancang tenant configuration, usage controls dan integrasi komersial berdasarkan kebutuhan yang dikonfirmasi.

Revisi terkini: [laporan OCR end to end](ocr/OCR_REVISION_REPORT.md) dan [root cause](ocr/OCR_ROOT_CAUSE_ANALYSIS.md) merekam source Maryland yang sama, 5→14 field, auto-scan, diagnostik opt-in dan tiga regresi inferensi nyata.
