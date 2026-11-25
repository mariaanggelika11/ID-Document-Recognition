# Deployment guide

Local Compose adalah baseline Linux CPU. Docker belum diasumsikan tersedia pada host pengembangan ini; bukti eksekusi ada di laporan QA. Jalankan `docker compose config` lalu build/inference smoke di host Docker sebelum menganggap konfigurasi terverifikasi.

1. Buat key acak melalui `scripts/configure_local.py` atau secret manager. Jangan commit `.env`.
2. Bangun image backend/frontend, pre-provision model dan catat digest/model hashes.
3. Jalankan Compose; frontend bind loopback dan backend tidak memiliki published port.
4. Untuk akses bersama, tempatkan reverse proxy HTTPS dengan autentikasi pengguna di depan **seluruh** aplikasi, termasuk route proxy OCR. Service key backend tidak menggantikan login pengguna.
5. Tetapkan body limit ingress minimal sesuai konfigurasi aplikasi, timeout lebih panjang dari inference timeout, rate limit global, resource quotas dan request-body logging off.
6. Health `/api/health` untuk liveness. Readiness `/api/ready` membutuhkan key dan memuat model; jangan sering memanggilnya saat worker sibuk.
7. Tinjau temporary upload spooling, swap, crash dumps, volumes dan APM. Dokumen tidak boleh masuk cache model atau backup permanen.
8. Jalankan release checklist, benchmark layout berizin, security review dan rollback rehearsal.

Tidak ada deployment publik otomatis, database, tenant roles, managed API key lifecycle atau GPU image. Gunakan orchestration dan secret manager sesuai host produksi. Menaikkan jumlah worker API akan memuat salinan model per proses dan mengubah rate-limit semantics; ukur memori/latensi sebelum menambah worker. Rate limiter saat ini per proses.

Sites hosting menjalankan Cloudflare Workers, bukan runtime Python/Paddle. Karena itu paket OCR ini memerlukan host/container Python yang mendukung native inference. Frontend kosong tanpa backend yang dapat dijangkau tidak memenuhi definisi selesai; tidak ada live URL yang diklaim untuk paket lokal ini.
