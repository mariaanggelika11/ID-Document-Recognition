# Product Requirements Document

Janji MVP: operator memilih foto front, memperoleh hasil OCR berbukti, memeriksa field yang memerlukan perhatian, mengoreksi, lalu mengekspor JSON. UI menggunakan bahasa Inggris; materi implementasi menjelaskan batas kemampuan secara eksplisit.

| ID | Prioritas | Perilaku produk |
|---|---|---|
| M01 | MUST HAVE | Upload JPEG/PNG/WebP dan drag-and-drop, preview, replace, remove |
| M02 | MUST HAVE | Kamera hanya setelah tindakan pengguna; capture, preview, retake dan pesan izin |
| M03 | MUST HAVE | Validasi file/content/decode, batas ukuran dan metrik kualitas |
| M04 | MUST HAVE | OCR engine nyata terpisah dari parser; unavailable menjadi error |
| M05 | MUST HAVE | Ekstraksi field terstruktur dengan hubungan posisi label/nilai |
| M06 | MUST HAVE | Kandidat yurisdiksi dengan kemungkinan unknown; registry 51 |
| M07 | MUST HAVE | Normalisasi aman, null untuk tak terbaca, nomor sebagai string |
| M08 | MUST HAVE | Validasi format dan konsistensi field |
| M09 | MUST HAVE | Skor OCR/asosiasi terpisah; confidence kebenaran null jika belum dikalibrasi |
| M10 | MUST HAVE | Missing/invalid/uncertain terlihat dan requires_review konsisten |
| M11 | MUST HAVE | Koreksi manual direvalidasi dengan provenance dan raw evidence tetap ada |
| M12 | MUST HAVE | Hasil terstruktur dan panel dokumen dengan evidence overlay |
| M13 | MUST HAVE | Copy/download JSON dan scan ulang |
| M14 | MUST HAVE | API FastAPI dan proxy server yang menjaga secret |
| M15 | MUST HAVE | Timeout, backend unavailable, retry/cancel dan error actionable |
| M16 | MUST HAVE | Kontrol input, auth konfigurabel, pembatasan sumber daya dan privacy-safe output |
| M17 | MUST HAVE | Pengujian otomatis dan build dapat diulang |
| M18 | MUST HAVE | Evaluasi, laporan sampel dan cakupan yang tidak menyamakan registry dengan validasi |
| S01 | SHOULD HAVE | Profil per desain dan rekomendasi recapture yang tervalidasi |
| S02 | SHOULD HAVE | Benchmark mobile, operator study, audit akses dan worker process isolation |
| C01 | COULD HAVE | GPU benchmark, layout model/VLM lokal, SDK dan antrean batch |
| X01 | OUT OF SCOPE | Sisi belakang/PDF417, passport, non-driver ID, mDL, DMV, face matching, billing |

Rilis berfungsi lokal memerlukan frontend/backend berjalan, OCR aktual dieksekusi, koreksi/ekspor terhubung, tes lulus, dan batas verifikasi dilaporkan. Rilis pilot memerlukan data berizin, uji layout yang disetujui dan akses terautentikasi. Rilis produksi merupakan gate terpisah dengan evaluasi akurasi dan keamanan; tidak dapat disimpulkan dari UI atau unit test.
