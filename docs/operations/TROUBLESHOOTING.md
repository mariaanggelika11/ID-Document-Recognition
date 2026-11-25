# Troubleshooting

| Gejala | Tindakan |
|---|---|
| Backend not configured / 401 | Pastikan `OCR_API_KEY` backend sama dengan `BACKEND_API_KEY` server Next; restart kedua proses setelah perubahan env |
| Health OK, readiness 503 | Periksa dependensi native, versi Python, model cache/direktori dan koneksi unduh model; health bukan bukti engine siap |
| OCR timeout / busy | Tunggu inference yang berjalan selesai, gunakan gambar lebih kecil dan jelas; cancellation browser tidak membunuh thread native |
| Model download gagal | Provision model berizin di lokasi lokal dan gunakan env model-dir; jangan mengganti error dengan dummy JSON |
| Camera denied / unavailable | Izinkan kamera di browser, gunakan localhost/HTTPS, atau upload JPEG/PNG/WebP |
| Banyak field kosong | Periksa rotasi/kualitas/label; layout generic belum tervalidasi; koreksi manual dan ekspor dengan provenance |
| Date invalid / ambiguous | Baca tanggal tercetak, masukkan ISO `YYYY-MM-DD`; jangan menebak nilai |
| Payload too large | Kecilkan ukuran byte/resolusi tanpa menghilangkan keterbacaan, gunakan gambar still |
| Preview/overlay tidak selaras | Pastikan gambar tidak dirotasi ulang setelah OCR; lakukan scan ulang setelah rotasi |
| Python import app gagal | Jalankan uvicorn dengan `--app-dir backend`; pytest gunakan `-c backend/pyproject.toml` |
| Playwright browser missing | Pasang Chromium atau gunakan executable Chrome yang dikonfigurasi; jangan klaim browser test lulus tanpa eksekusi |

Gunakan request ID dan kode error untuk diagnosa. Jangan menyalin nomor lisensi, alamat, DOB, image bytes atau service key ke issue/log publik.
