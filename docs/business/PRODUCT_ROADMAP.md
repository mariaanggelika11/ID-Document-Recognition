# Product roadmap

| Tahap | Deliverable | Gate keluar | Nilai / kompleksitas / privasi / biaya |
|---|---|---|---|
| Fondasi lokal | OCR modular, UI capture/review/export, tests, docs | Inference asli di host didukung + alur integrasi; batas diuji dilaporkan | Nilai tinggi; kompleksitas sedang; PII memori saja; CPU/model setup |
| Pilot desain terbatas | Sampel berizin, anotasi, profil versioned, benchmark mobile | Akurasi/review/latency per desain dengan CI dan jumlah sampel; operator study | Nilai tertinggi; kompleksitas tinggi; consent/retensi wajib; anotasi/review |
| Staging hardened | Auth operator, TLS, process workers, monitoring aman, dependency review | Threat assessment dan security tests; rollback drill; tak ada akses publik terbuka | Nilai tinggi; kompleksitas sedang–tinggi; risiko akses berkurang; operasi |
| Ekspansi yurisdiksi | Prioritas CA/TX/FL/NY/WA/IL/GA/PA/AZ/MA bila data tersedia | Setiap generasi/varian punya sampel terpisah; tidak menyimpulkan desain lama dari desain baru | Nilai tergantung pelanggan; data menjadi biaya utama |
| Optimasi model | Banding spatial rules, state profiles, layout model, VLM lokal | Peningkatan terukur pada holdout dengan biaya/latency dan lisensi diterima | Potensi tinggi; kompleksitas/hardware tinggi; data tetap lokal |
| Komersialisasi | Tenant policy/key management, quota, SDK, deployment enterprise | Reliability dan unit economics terukur; isolasi tenant dan akses diaudit | Nilai integrasi; biaya dan kontrol meningkat |

Target 99% critical-field exact match pada supported high-quality pilot documents adalah usulan, bukan baseline. Tidak ada tanggal komitmen nasional tanpa inventaris data/desain. Billing, webhooks, analytics dan database hasil tidak mendahului reliability OCR.
