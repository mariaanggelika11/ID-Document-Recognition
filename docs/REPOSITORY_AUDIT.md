# Audit repositori — 24 November 2026

Direktori awal `/Users/maria/Documents/Project Indo/AI DL` kosong, termasuk file tersembunyi. `git status --short` mengembalikan “not a git repository”. Tidak ada README, kontrak, dependensi, test, konfigurasi, model, maupun dataset lokal. Tidak ada aplikasi lama yang ditimpa. Git diinisialisasi setelah audit; belum ada remote atau publikasi.

## Referensi yang ditinjau

- [MiniAiLive demo](https://demo.miniai.live/id-recognition): alur unggah/kamera dan tampilan hasil menjadi pembanding kebutuhan saja. Tidak memanggil API demo.
- [MiniAiLive playground](https://github.com/MiniAiLive/FaceRecognition-IDRecognition-Playground-Next.JS): README menggambarkan demo SDK berlisensi komersial. Tidak mengambil SDK, aset, atau kode.
- [AUTOID-VERIF](https://github.com/mariaanggelika11/AUTOID-VERIF): README publik menyebut barcode belakang dan pencocokan foto tersimpan. Ini berbeda dari batas produk OCR sisi depan; tidak di-clone dan tidak diubah. Tinjauan ini terbatas pada README publik, bukan audit implementasi lengkap repo tersebut.

## Lingkungan awal dan kesenjangan

macOS arm64, Node 24.18.1, npm 11.16.0, Python bawaan 3.9.6. Tidak ditemukan Docker, Tesseract, uv, PaddleOCR, FastAPI, OpenCV, Pillow, atau pytest pada PATH/Python awal. DNS shell dibatasi sandbox; pengunduhan dependensi memerlukan jalur eksekusi berizin. Tidak ada GPU atau dataset berizin yang diasumsikan tersedia.

Seluruh kemampuan produk merupakan pekerjaan baru. Prioritas: kontrak bersama → input aman dan inferensi nyata → ekstraksi berbasis bukti → koreksi/ekspor → integrasi → pengujian → evaluasi. Database, biometrik, barcode belakang, billing, dan klaim verifikasi identitas dikecualikan.

## Keputusan awal

Satu monorepo dengan `frontend/` Next.js dan `backend/` FastAPI. Engine lokal melalui adapter PaddleOCR; mock hanya untuk test transport deterministik. Registry 51 yurisdiksi adalah metadata, bukan bukti akurasi layout. Dokumentasi bisnis/evaluasi disusun paralel dengan implementasi agar tidak menunda alur nyata. Deploy publik ditunda sampai host Python, TLS, autentikasi pengguna dan kontrol produksi tersedia.
