# Clearline — US Driver License Front OCR

Aplikasi independen untuk mengambil informasi lisensi mengemudi AS sisi depan dari gambar melalui OCR lokal. Next.js menyediakan upload/kamera, review berbasis bukti, koreksi dan ekspor JSON. FastAPI memvalidasi gambar, menjalankan PaddleOCR, mengekstrak field secara spasial dan menilai kebutuhan review.

**Status:** fondasi development. Registry mencakup 50 negara bagian + D.C.; belum ada layout resmi yang tervalidasi dengan dataset berizin. Skor belum terkalibrasi. OCR bukan verifikasi identitas, keaslian dokumen atau status DMV. Hasil implementasi dan pengujian aktual: [laporan engineering](docs/ENGINEERING_REPORT.md) dan [hasil QA](docs/qa/TEST_RESULTS.md).

Revisi ekstraksi Maryland sudah diuji pada file sumber yang sama: **5 → 14 field terisi**, tiga tanggal ISO dan alamat lengkap. Analisis kini dimulai setelah tombol Analyze document diklik. Bukti dan batas cakupan: [laporan revisi OCR](docs/ocr/OCR_REVISION_REPORT.md).

Tampilan dan JSON unduhan hanya menyertakan informasi penting yang terbaca: nomor/kelas SIM, nama yang tercetak, tanggal lahir/terbit/berlaku, alamat dan penerbit. Field kosong, kelompok kosong dan atribut fisik disembunyikan. Raw OCR yang belum ternormalisasi tetap tersedia untuk review; source/provenance koreksi tetap dipertahankan.

Jalur OCR umum kini menangani nama majemuk, nama terpecah, variasi label/nomor field, serta foto terputar. Dua pembaca lokal mempertahankan bukti dan menandai perbedaan untuk review. Pada 24 gambar sintetis dari enam layout, nama sesuai persis naik **17/24 → 24/24**, dan field tercetak **87/120 → 120/120**. Ini belum membuktikan semua foto/desain asli terbaca akurat. Bukti dan batas pengujian: [robustness umum](docs/ocr/GENERAL_ROBUSTNESS_REPORT.md).

Foto dengan kartu kecil di dalam layar/artikel memperoleh pembacaan ulang area kartu dari piksel asli. Capture kamera mengambil frame preview langsung, dengan orientasi dan ukuran yang sama seperti preview. Riwayat perbaikan dan pengujian: [revisi kamera](docs/ocr/CAMERA_CAPTURE_REVISION.md).

Revisi kualitas berikutnya memperbaiki asosiasi nama/alamat pada foto miring, menambah fallback batas visual tanpa judul OCR, mempertahankan nilai yang terbaca antarpemindaian, serta menyediakan **Adjust crop** dan panduan kualitas lokal. Pada 18 kondisi baru, field tepat naik **126/159 → 156/159**; tiga nilai pada probe Maryland 500 piksel tetap belum terasosiasi dengan aman. Bukti lengkap, batas dan file yang diubah: [laporan kualitas terbaru](docs/ocr/URGENT_QUALITY_REPORT.md).

## Jalankan lokal

Untuk komputer ini yang sudah disiapkan, cukup **klik dua kali `Start Clearline.command`**. Backend dan frontend berjalan bersama, lalu browser terbuka otomatis. Biarkan jendela Terminal terbuka; tekan **Ctrl+C** untuk berhenti.

Alternatif satu perintah dari folder proyek:

```sh
npm start
```

### Setup pertama pada komputer baru

Prasyarat: Python 3.11 dan Node 24; koneksi internet diperlukan saat memasang dependensi dan pertama mengunduh model. Gunakan data sintetis saat menyiapkan lingkungan.

```sh
python3.11 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.lock
python3 scripts/configure_local.py
npm --prefix frontend ci
```

Terminal backend, dari root proyek:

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
.venv/bin/python -m ruff check backend/app backend/tests
python3 -m unittest discover -s evaluation/tests -v
python3 -m evaluation.evaluate evaluation/fixtures/manifest.json --output /tmp/metric-selftest.json
npm --prefix frontend run typecheck
npm --prefix frontend run lint
npm --prefix frontend run build
npm --prefix frontend run test:e2e
```

Playwright memerlukan browser terpasang; lihat [panduan lokal](docs/operations/LOCAL_SETUP.md). Fixture evaluator adalah prediksi buatan untuk memeriksa formula metrik, **bukan benchmark OCR**. Inferensi sintetis nyata dijalankan terpisah melalui `backend/scripts/smoke_ocr.py`.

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
| `backend/` | FastAPI, CV, PaddleOCR adapter, ekstraksi, validasi, tests |
| `evaluation/` | Manifest, inference runner lokal, metrik, coverage gap |
| `docs/business/` | BRD/PRD/FSD/SRS, stories, aturan, roadmap dan risiko |
| `docs/architecture/` | Diagram, kontrak, keputusan, data flow |
| `docs/security/` | Threat model, privasi, retensi dan release gates |
| `docs/qa/` | Rencana dan bukti pengujian |
| `docs/operations/` | Setup, deployment, troubleshooting dan release |

API: `GET /api/health`, `GET /api/ready`, `POST /api/v1/ocr/driver-license/front`, `POST /api/v1/ocr/review`, registry dan capabilities. Dokumentasi OpenAPI lokal: http://127.0.0.1:8000/docs. Semua endpoint API selain health memerlukan header `X-API-Key`. Kontrak: [backend/CONTRACT.md](backend/CONTRACT.md).

Tidak memakai SDK, model, aset atau API proprietary MiniAiLive; referensi tersebut hanya pembanding kebutuhan. Tidak ada dataset identitas asli disertakan. Lisensi komponen dan model harus ditinjau ulang sebelum distribusi komersial; lihat [keputusan AI](docs/ai/AI_MODEL_SELECTION.md).

## UI sederhana dan analisis manual

Upload atau **Take a photo** menampilkan preview terlebih dahulu. Klik **Analyze document** untuk menjalankan OCR. Crop dan rotasi juga menunggu klik Analyze; tidak ada OCR otomatis setelah mengganti gambar. Panel kanan menyediakan Extracted text, Extracted image dan JSON. Edit details membuka koreksi, sedangkan Adjust crop mempertahankan piksel asli. Tampilan mengambil inspirasi pola input/output dari [demo MiniAiLive](https://demo.miniai.live/id-recognition); backend tetap milik Clearline.

Tab **Extracted image** menampilkan Document, Ghost portrait, Portrait, dan Signature yang ditemukan, dengan unduhan JPEG per gambar. Proporsi potongan dipertahankan; bagian yang tidak terdeteksi tidak diberi placeholder. Text regions tersedia sebagai panel lipat di tab ini. Portrait/ghost dan tanda tangan merupakan kandidat deteksi lokal yang perlu diperiksa, bukan verifikasi identitas/tanda tangan. Tidak ada gambar yang disimpan server; penggantian foto menghapus hasil sebelumnya dari UI. Detail kontrak ada di [backend/CONTRACT.md](backend/CONTRACT.md).

Hasil lama tidak berubah sendiri saat backend diperbarui. Saat kembali ke halaman, aplikasi membandingkan revisi pemrosesan dan menampilkan petunjuk **Analyze document** jika hasil berasal dari versi sebelumnya. Koreksi yang belum disimpan tetap dipertahankan. Peringatan **Review** berarti nilai perlu diperiksa; nilainya dapat sudah terisi dan berbeda dari kolom yang tidak terbaca.

Kolom **Sex** yang terbaca ditampilkan langsung pada hasil utama dan JSON. Jika label kecilnya terlewat tetapi ada kandidat label yang terlihat, OCR mencoba membaca ulang area tersebut secara terbatas dari piksel asli. Nilai hanya diterima bersama label yang terbaca kembali dan asosiasi spasial yang valid.
