# Local setup

Untuk komputer yang sudah disiapkan, jalankan **`npm start` dari root proyek** atau klik dua kali **`Start Clearline.command`** di Finder. Satu launcher menyalakan backend dan frontend, menunggu layanan sehat, lalu membuka browser. Ctrl+C menutup keduanya. Klik kedua memakai aplikasi yang sudah berjalan; port yang dipakai layanan lain tidak dihentikan otomatis.

Ikuti perintah lengkap di README. Python 3.11 direkomendasikan karena dependensi native OCR; Python bawaan macOS 3.9 bukan runtime target. Pada mesin ini interpreter mandiri berada di `.runtime/` dan environment aplikasi di `.venv/`; keduanya diabaikan Git dan diperlukan oleh launcher. Bootstrap installer dan environment percobaan lama sudah dibersihkan setelah setup selesai.

Jika menggunakan runtime proyek yang sudah tersedia pada mesin ini:

```sh
.venv/bin/python --version
.venv/bin/python -m uvicorn app.main:app --app-dir backend --env-file backend/.env --host 127.0.0.1 --port 8000 --no-access-log
```

Frontend menjalankan `npm --prefix frontend run dev`; key dimuat otomatis dari `frontend/.env.local`. Backend memuat env melalui `--env-file`. Jangan mengganti key menjadi `NEXT_PUBLIC_BACKEND_API_KEY`.

## API langsung

```sh
set -a
source backend/.env
set +a
curl --fail-with-body http://127.0.0.1:8000/api/health
curl --fail-with-body -H "X-API-Key: $OCR_API_KEY" http://127.0.0.1:8000/api/ready
curl --fail-with-body -H "X-API-Key: $OCR_API_KEY" -F 'file=@/path/to/authorized-front.png;type=image/png' http://127.0.0.1:8000/api/v1/ocr/driver-license/front
```

Hindari menyimpan respons nyata dalam shell log atau shared terminal. Contoh path bukan sample yang disertakan. Gunakan hanya dokumen yang pengguna berwenang proses.

## Model cache

Paddle memuat dua model sesuai `backend/.env.example`. Internet diperlukan jika cache belum tersedia. Untuk deployment, siapkan direktori model yang diaudit dan set `OCR_DETECTION_MODEL_DIR` / `OCR_RECOGNITION_MODEL_DIR`, simpan hash dan lisensinya. Jangan memindahkan gambar identitas ke cache model. Readiness memicu load model; health hanya memeriksa proses.

`requirements.lock` mengunci environment dev+OCR yang diuji pada Python 3.11/macOS arm64. `requirements-runtime.lock` menghilangkan test tooling dan dipakai Docker. Validasi kembali wheel native pada Linux/arsitektur target sebelum rilis. Regenerasi lock dengan uv setelah perubahan pin yang disengaja; jangan memasang wrapper lama dengan PaddleX terbaru tanpa batas kompatibilitas. `scripts/configure_local.py` menetapkan model-only caches di workspace agar model yang sudah diunduh dapat dipakai ulang.

## Browser tests

```sh
cd frontend
npx playwright install chromium
npm run test:e2e
```

Di mesin dengan Chrome sistem dan konfigurasi test yang mendukungnya, browser tersebut dapat dipakai tanpa mengunduh Chromium tambahan. Test transport menggunakan respons sintetis berlabel pada test runner; produksi tetap memanggil backend nyata. Kamera perlu diuji terpisah pada perangkat asli.

## Evaluasi data berizin

```sh
set -a
source backend/.env
set +a
python3 -m evaluation.run_inference /private/path/manifest.json --api-key-env OCR_API_KEY
python3 -m evaluation.evaluate /private/path/manifest.json --output /private/path/aggregate-report.json
```

Runner hanya menerima endpoint loopback dan menolak redirect, menyimpan prediksi dengan izin file terbatas. Manifest/annotation: `evaluation/README.md`. Jangan mengunggah sample asli ke Git, public folder atau CI artifacts.
