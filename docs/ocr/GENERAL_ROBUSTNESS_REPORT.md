# General OCR robustness — 25 November 2026

Pengujian ini menilai perbaikan jalur OCR umum pada **24 gambar sintetis dari enam layout**, bukan hanya contoh Maryland. Semua 24 input sesudah perbaikan memakai SHA-256 yang sama dengan baseline. Inferensi memakai PaddleOCR CPU yang sebenarnya, tanpa respons mock, tanpa API inferensi eksternal dan tanpa nilai anotasi sebagai masukan runtime.

Enam layout menguji label `FN`/`LN`, nomor field, label dan nilai terpisah, nama keluarga/nama pemberian bertumpuk, dua kolom, suffix, serta `Full name` yang dipertahankan utuh. Nama fiktif mencakup apostrof, tanda hubung, nama keluarga majemuk dan beberapa nama pemberian. Setiap layout diuji dalam kondisi bersih, lebih gelap dengan sedikit blur/kemiringan/JPEG, perspektif dengan teks artikel di luar kartu, serta rotasi 90°/180°/270° tanpa EXIF.

| Ukuran | Baseline | Sesudah perbaikan |
| --- | --- | --- |
| Kasus dengan semua anotasi, penerbit dan jenis dokumen sesuai | 16/24 | 24/24 |
| Kasus dengan semua nama tercetak sesuai persis | 17/24 | 24/24 |
| Field nama tercetak sesuai persis | 35/48 | 48/48 |
| Semua field tercetak yang dianotasi sesuai persis | 87/120 | 120/120 |
| Kesalahan karakter nama / karakter referensi | 119/440 | 0/440 |
| Komponen nama yang tidak tercetak tetap kosong | 24/24 | 24/24 |

Pemeriksaan nilai kosong pada baris terakhir **tidak masuk pembilang/penyebut akurasi OCR**. Anotasi tercetak terdiri dari nama, nomor lisensi, tanggal lahir dan kedaluwarsa. Perbaikan alamat yang terlihat pada pembacaan kedua tidak dihitung sebagai keberhasilan tambahan di skor ini.

| Kondisi, masing-masing enam gambar | Field benar sebelum | Field benar sesudah | Field nama benar sebelum | Field nama benar sesudah |
| --- | --- | --- | --- | --- |
| Bersih | 29/30 | 30/30 | 11/12 | 12/12 |
| Cahaya/blur ringan/kemiringan/JPEG | 28/30 | 30/30 | 12/12 | 12/12 |
| Perspektif dan teks luar kartu | 30/30 | 30/30 | 12/12 | 12/12 |
| Rotasi ortogonal | 0/30 | 30/30 | 0/12 | 12/12 |

Baseline gagal pada semua gambar yang diputar. Pada gambar bersih lainnya, OCR sudah membaca potongan `VAN` dan `DER MEER`, tetapi parser memilih hanya potongan pertama. Pada kondisi lebih gelap, OCR membaca label seperti `LICENSENUMBER` dan `DATE OFBIRTH`, tetapi pencocokan label menolak spasi yang hilang. Perbaikan kini menangani nama majemuk dan variasi label tanpa memakai koordinat atau nilai identitas dari fixture.

Runtime menggunakan recognizer utama `en_PP-OCRv4_mobile_rec`, pembacaan ulang gambar secara terbatas bila informasi penting belum lengkap, lalu pembanding lokal `en_PP-OCRv5_mobile_rec`. Pembanding dapat mengisi nilai berlabel yang belum terbaca atau mempertahankan lebih banyak pemisah kata yang benar-benar muncul pada hasil OCR. Karakter yang berbeda tidak dipilih berdasarkan nilai anotasi. Ketidaksepakatan menyimpan kedua sumber dan membutuhkan review. Catatan pembanding tetap tersedia pada nama dan tanggal setelah validasi; seluruh referensi evidence hasil akhir valid.

Pada 24 kasus ini, pembacaan kedua benar-benar dijalankan untuk seluruh kasus. Teramati **2–5 inferensi per gambar**, di bawah anggaran pembacaan terkonfigurasi tujuh; tidak ada retry atribut pendek pada set ini. Durasi CPU yang diamati adalah **3,31–12,33 detik**, median **5,57 detik**, dibanding median baseline **2,27 detik**. Durasi mencakup pembacaan gambar, ekstraksi, pembacaan tambahan dan perbandingan model; awal proses dapat mencakup pemuatan model. Ini observasi pada mesin lokal dengan pekerjaan lain berjalan, bukan SLA atau benchmark kecepatan yang dikendalikan.

Hasil 24/24 ini adalah kelulusan regresi pada gambar yang dibuat untuk pengujian. **Ini tidak membuktikan semua foto atau seluruh desain SIM AS terbaca benar.** Header enam negara bagian hanya konteks uji, bukan enam desain resmi yang tervalidasi. Dataset ini tidak mengukur kamera fisik, font/desain asli, pantulan, occlusion, blur berat, label hilang, seluruh variasi nama atau foto kamera terbaru yang ditunjukkan pengguna. Akurasi operasional tetap memerlukan dataset dokumen berizin yang mewakili kondisi penggunaan, dengan anotasi independen. Nilai nama tidak ditebak ketika bukti yang cukup tidak tersedia; skor model belum terkalibrasi sebagai peluang kebenaran.

Sumber pengujian:

- [Manifest dan batas fixture](../../backend/tests/fixtures/robustness/README.md).
- [Baseline lengkap](before-after/general-baseline.json).
- [Hasil akhir lengkap](before-after/general-after.json).
- [Pembuat fixture](../../backend/scripts/create_robustness_fixtures.py) dan [runner OCR sebenarnya](../../backend/scripts/check_robustness.py).

Jalankan ulang input yang sama:

```sh
.venv/bin/python backend/scripts/check_robustness.py --reuse-fixtures \
  --recognition-model en_PP-OCRv4_mobile_rec \
  --report /private/tmp/clearline-general-final.json
```

Tidak ada foto identitas asli, portrait atau artwork keamanan resmi di fixture maupun laporan ini. Respons OCR terperinci tetap berada di direktori sementara privat; laporan tersimpan hanya menggunakan data fiktif yang dibuat untuk pengujian.

Verifikasi implementasi: **242 tes backend/evaluator** dan **17 tes browser** lulus; Ruff, typecheck dan lint lulus. Tiga pemeriksaan browser tambahan memakai server dan kedua model lokal yang sebenarnya: kartu New York terputar, nama lengkap Virginia utuh, dan nama keluarga majemuk/suffix Florida. Semua nilai API, input review, JSON ringkas dan kotak evidence dalam koordinat gambar asal sesuai. [Hasil browser nyata](before-after/general-live-browser.json) dan [screenshot sintetis](../ui-ux/general-name-review.png) disimpan terpisah dari benchmark 24 gambar. Pengambilan gambar kamera fisik belum diuji pada kumpulan ini.
