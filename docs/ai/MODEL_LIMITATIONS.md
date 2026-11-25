# Batas kemampuan model

- Teks kecil, security background, glare, embossing, blur, crop, portrait/landscape dan generasi desain dapat mengubah OCR secara material; belum ada benchmark representative.
- Deteksi kontur kartu bersifat heuristik. Tidak ada jaminan menemukan tepi, mengoreksi perspektif, atau menilai cropping/glare secara akurat di semua foto. Indikator kualitas perlu kalibrasi terhadap outcome OCR.
- Generic label/spatial parser dapat salah mengasosiasikan kolom, multiline atau label bernomor. Missing lebih aman daripada mengisi nama/nomor rekaan. Semua field kritis unresolved memerlukan manusia.
- Header state classifier dapat salah pada teks ambigu. Registry 51 nama hanya memungkinkan representasi dan pelaporan, bukan dukungan desain.
- Profil layout state/generasi resmi belum tersedia. Tidak ada akurasi per REAL ID, vertical, CDL, atau legacy yang telah diukur.
- Confidence kebenaran tetap null. Skor engine/association tidak menunjukkan probabilitas data benar; confidence calibration menunggu dataset independen.
- Document type recognition masih heuristik dan bukan classifier keaslian atau jaminan penolakan dokumen unsupported.
- REAL ID star, foto wajah, physical security features, back barcode dan DMV tidak diperiksa. Tidak ada identity verification, fraud detection, maupun bukti lisensi aktif.
- API key backend bukan autentikasi operator multi-tenant. HMAC melindungi hasil mesin dari perubahan di luar payload koreksi; key rotation membatalkan token lama. Koreksi tidak menjadi audit record pengguna yang tahan lama.
- Model/package version dan nama bobot dicatat, tetapi nama model tidak menggantikan verifikasi checksum artefak. Rilis produksi perlu cache bobot yang diaudit, checksum, dependency lock, dan pembatasan egress.
- Dependency OpenCV memakai distribusi contrib yang diwajibkan PaddleX. Container memerlukan library sistem walaupun tidak menggunakan GUI; build/inferensi Linux perlu diverifikasi terpisah dari tes macOS.
- Timeout native inference tidak sama dengan kill process; production isolation perlu worker proses/resource limit yang lebih kuat.

Lihat [cakupan](JURISDICTION_COVERAGE.md) dan [QA results](../qa/TEST_RESULTS.md) untuk status bukti lokal. Jangan mengekstrapolasi smoke test sintetis menjadi kesiapan produksi.
