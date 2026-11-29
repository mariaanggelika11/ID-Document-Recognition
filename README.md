# Clearline — US Driver License Front OCR

Aplikasi independen untuk mengambil informasi lisensi mengemudi AS sisi depan dari gambar melalui OCR lokal. Next.js menyediakan upload/kamera, review berbasis bukti, koreksi dan ekspor JSON. FastAPI memvalidasi gambar, menjalankan PaddleOCR, mengekstrak field secara spasial dan menilai kebutuhan review.

**Status:** fondasi development. Registry mencakup 50 negara bagian + D.C.; belum ada layout resmi yang tervalidasi dengan dataset berizin. Skor belum terkalibrasi. OCR bukan verifikasi identitas, keaslian dokumen atau status DMV. Hasil implementasi dan pengujian aktual: [laporan engineering](docs/ENGINEERING_REPORT.md) dan [hasil QA](docs/qa/TEST_RESULTS.md).

Revisi terbaru: [fallback Maryland per baris, 29 November 2026](docs/ocr/MARYLAND_ROW_FALLBACK_2026_11_29.md). Pada satu contoh pengguna, label kecil dan nilai nama/tanggal/sex dipulihkan melalui satu pembacaan area data sebelum retry umum. Tiga pengukuran warm menghasilkan median **8,48s → 3,83s**, panggilan OCR **5 → 2**, dan field API terisi **9 → 14**. Regresi aktual 48 gambar sintetis tetap konsisten; angka satu contoh ini bukan ukuran akurasi foto nyata secara umum.

Revisi sebelumnya: [analisis dan perbaikan dari contoh pengguna, 28 November 2026](docs/ocr/USER_EXAMPLE_ACCURACY_REVISION_2026_11_28.md). Alamat/tanggal terbit Maryland dan sex/height/DD Virginia dipulihkan; endorsement yang berasal dari baris tetangga diperbaiki. Pada 45 gambar sintetis yang sama, field benar naik **356/377 → 375/377 (99,47%)**, dokumen lengkap termasuk alamat **33/45 → 38/45 (84,44%)**. Angka field tersebut adalah hasil development sintetis; target 99% foto nyata/dokumen lengkap belum tervalidasi. Supplement tiga kartu tetap 58/58 field, terpisah dari cohort utama.

[Matriks 51 wilayah](docs/coverage/jurisdiction-matrix.md) membedakan registry, implementasi generik, pengujian dan validasi: **0 wilayah diuji dengan foto nyata berizin dan label manusia, 0 tervalidasi**. Contoh pengguna tanpa ground truth manusia dilaporkan terpisah. [Audit 51 yurisdiksi sebelumnya](docs/ocr/JURISDICTION_AUDIT_2026_11_28.md) menyimpan baseline dan riwayat sebelum revisi ini.

[Cleanup source, 29 November 2026](docs/qa/CODE_CLEANUP_2026_11_29.md) menyeragamkan format dan menghapus kode yang tidak digunakan. Regresi aktual pada 48 gambar sintetis mempertahankan nilai ekstraksi sebelum cleanup.

## Jalankan lokal

Untuk komputer ini yang sudah disiapkan, cukup **klik dua kali `Start Clearline.command`**. Backend dan frontend berjalan bersama, lalu browser terbuka otomatis. Biarkan jendela Terminal terbuka; tekan **Ctrl+C** untuk berhenti.

Alternatif satu perintah dari folder proyek:

```sh
npm start
```

Untuk Android, gunakan `npm run android` atau buat APK pengujian dengan `npm run android:apk`. Lihat [panduan Android](docs/operations/ANDROID_APP.md) dan [README mobile](mobile/README.md).

### Setup pertama pada komputer baru

Prasyarat: Python 3.11 dan Node 24; koneksi internet diperlukan saat memasang dependensi dan pertama mengunduh model. Gunakan data sintetis saat menyiapkan lingkungan.

```sh
python3.11 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.lock
python3 scripts/configure_local.py
npm --prefix frontend ci
npm --prefix frontend run build
npm start
```

Untuk mengembangkan source dengan hot reload, gunakan dua terminal. Terminal backend dari root proyek:

```sh
.venv/bin/python -m uvicorn app.main:app --app-dir backend --env-file backend/.env --host 127.0.0.1 --port 8000 --no-access-log
```

Terminal frontend:

```sh
npm --prefix frontend run dev
```

Buka http://127.0.0.1:3000. Service key di `backend/.env` dan `frontend/.env.local` dibuat sama secara acak, tidak dicetak dan tidak masuk Git. Script konfigurasi tidak menimpa file yang ada. Kamera memerlukan localhost atau HTTPS dan izin pengguna. Pertama kali OCR dapat lebih lambat karena memuat model; readiness terpisah dari health.

## Verifikasi

```sh
.venv/bin/python -m pytest -c backend/pyproject.toml backend/tests -v
.venv/bin/python -m ruff check backend evaluation scripts
python3 -m unittest discover -s evaluation/tests -v
python3 -m evaluation.evaluate evaluation/fixtures/manifest.json --output /tmp/metric-selftest.json
npm --prefix frontend run typecheck
npm --prefix frontend run lint
npm --prefix frontend run build
npm --prefix frontend run test:e2e
```

Playwright memerlukan browser terpasang; lihat [panduan lokal](docs/operations/LOCAL_SETUP.md). Fixture evaluator adalah prediksi buatan untuk memeriksa formula metrik, **bukan benchmark OCR**. Inferensi sintetis nyata dijalankan terpisah melalui `backend/scripts/smoke_ocr.py`.

## Merapikan source

Jalankan dari root proyek setelah dependensi terpasang:

```sh
npm run format
npm run format:check
```

Ruff merapikan seluruh Python, sedangkan Prettier merapikan TypeScript, JavaScript, CSS dan konfigurasi frontend. CI memeriksa format dan lint; TypeScript juga menolak variabel serta parameter yang tidak dipakai.

## Docker

```sh
python3 scripts/configure_local.py
docker compose up --build
```

Jika konfigurasi sudah dibuat, langsung jalankan Compose. Frontend hanya dipublikasikan pada `127.0.0.1:3000`; backend berada pada jaringan internal. Belum ada autentikasi operator/tenant, sehingga akses bersama memerlukan gateway TLS berautentikasi. Jangan memublikasikan prototype tanpa gateway tersebut. Lihat [deployment](docs/operations/DEPLOYMENT_GUIDE.md).

## Struktur dan dokumentasi

| Lokasi | Tanggung jawab |
|---|---|
| `frontend/` | Next.js, acquisition, review, proxy kredensial server |
| `mobile/` | Android Capacitor, UI React bersama, kamera dan ekspor native |
| `backend/` | FastAPI, CV, PaddleOCR adapter, ekstraksi, validasi, tests |
| `evaluation/` | Manifest, inference runner lokal, metrik, coverage gap |
| `docs/business/` | BRD/PRD/FSD/SRS, stories, aturan, roadmap dan risiko |
| `docs/architecture/` | Diagram, kontrak, keputusan, data flow |
| `docs/security/` | Threat model, privasi, retensi dan release gates |
| `docs/qa/` | Rencana dan bukti pengujian |
| `docs/operations/` | Setup, deployment, troubleshooting dan release |

API: `GET /api/health`, `GET /api/ready`, `POST /api/v1/ocr/driver-license/front`, `POST /api/v1/ocr/review`, registry dan capabilities. Dokumentasi OpenAPI lokal: http://127.0.0.1:8000/docs. Semua endpoint API selain health memerlukan header `X-API-Key`. Kontrak: [backend/CONTRACT.md](backend/CONTRACT.md).

Tidak memakai SDK, model, aset atau API proprietary MiniAiLive; referensi tersebut hanya pembanding kebutuhan. Tidak ada dataset identitas asli disertakan. Lisensi komponen dan model harus ditinjau ulang sebelum distribusi komersial; lihat [keputusan AI](docs/ai/AI_MODEL_SELECTION.md).

## Alur penggunaan

1. Upload gambar atau pilih **Take a photo**.
2. Periksa preview; gunakan **Adjust crop** atau **Rotate** bila perlu.
3. Klik **Analyze document** untuk memulai OCR.
4. Periksa **Extracted text**, **Extracted image**, atau **JSON**; gunakan **Edit details** untuk koreksi.

Hasil utama dan JSON hanya menampilkan informasi penting yang terbaca. Alamat menggabungkan jalan, kota, state dan ZIP jika tersedia; alamat yang belum lengkap ditandai untuk review. Given names dipertahankan sesuai tulisan pada kartu, tanpa menebak pemisahan first/middle name. Atribut tambahan dapat disertakan dalam JSON melalui pilihan pengguna.

Tab gambar menampilkan kandidat Document, Ghost portrait, Portrait dan Signature yang terdeteksi beserta unduhannya. Hasil perlu diperiksa; deteksi gambar tidak memverifikasi identitas atau tanda tangan. Mengganti gambar menghapus hasil sebelumnya. Jika backend diperbarui, klik **Analyze document** lagi untuk memperbarui hasil.

Lihat [indeks dokumentasi](docs/README.md) untuk laporan terbaru, evaluasi, pengoperasian dan riwayat revisi. Model OCR di `.cache/paddlex/`, interpreter `.runtime/`, environment `.venv/`, dependensi frontend dan build aktif diperlukan agar launcher lokal tetap siap. Data/bukti evaluasi privat berada di `artifacts/private/` dan diabaikan Git.
