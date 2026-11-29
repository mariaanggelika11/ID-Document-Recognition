# Fallback Maryland per baris — 29 November 2026

Pembacaan umum tetap menjadi jalur pertama. Pada Driver License Maryland dengan header tegak yang terbaca kuat, nomor SIM dan satu anchor bertanda label yang independen, sistem kini mencoba satu pembacaan area data jika field identitas penting masih kosong. Tidak ada koordinat template tetap, nama/tanggal contoh yang ditanam ke kode, atau training baru.

## Penyebab dan perubahan

Pada contoh yang diberikan, OCR pertama membaca nilai nama serta tanggal tetapi melewatkan beberapa label merah kecil. Akibatnya generic extraction tidak mempunyai bukti cukup untuk memetakan nilainya, lalu tiga rotasi gambar menghabiskan waktu tanpa memulihkan field.

- Fallback mengelompokkan token OCR menurut baris, label, dan batas kolom. Nama panjang dapat dilengkapi dari token yang sama pada baris dan label yang sama; nilai yang bertentangan tidak menggantikan pembacaan utama.
- Satu area data ditentukan dari anchor yang benar-benar terlihat, dibaca dari piksel sumber, diperbesar secara terbatas dan diberi kontras kanal hijau untuk label berwarna. Geometri hasil OCR dipetakan kembali ke frame asli.
- Nilai baru memerlukan label dan asosiasi spasial yang kuat. Nama/tanggal memerlukan skor OCR minimal 0,8. Satu glyph sex M/F/X/U dapat dipertahankan mulai 0,7 hanya dengan label Sex exact berskor minimal 0,95 dan asosiasi minimal 0,9; nilainya tetap memerlukan review. Skor ini bukan probabilitas kebenaran yang terkalibrasi.
- Konteks Maryland yang sudah kuat dan tegak tidak menjalankan rotasi hanya karena nama/tanggal belum terpetakan. Gambar dengan orientasi/issuer tidak pasti tetap memakai retry umum.
- Konflik pembacaan diberi penjelasan pada UI dan mempertahankan nilai utama. Anggaran tujuh panggilan, batas waktu sepuluh detik, penolakan multicard dan opt-out retry tetap berlaku.

## Contoh pengguna, bukan benchmark akurasi

[Pengukuran aktual](followup/maryland-rows-example.json) memakai file sumber yang sama dan tiga pengulangan warm sebelum/sesudah:

| Ukuran | Sebelum | Sesudah |
| --- | --- | --- |
| Field API terisi | 9 | 14 |
| Panggilan OCR per analisis | 5 | 2 |
| Median durasi backend | 8.482,35 ms | 3.829,54 ms |

Given names, family name, tanggal lahir, tanggal kedaluwarsa dan sex dipulihkan; seluruh nilai yang sebelumnya terisi dipertahankan pada ketiga pengulangan. Penurunan median 54,85% berlaku untuk contoh ini dan pengukuran warm lokal tersebut. Jumlah field API mencakup komponen alamat dan atribut tambahan; header UI menghitung detail utama dengan alamat gabungan.

[Browser aktual tanpa mock](followup/maryland-rows-browser.json): dua analisis selesai, nol error browser/timeout/perbedaan API→editor→JSON; signed review serta dimensi/koordinat crop juga lulus. Foto/konten identitas tidak disalin ke laporan publik. Input ini tidak mempunyai anotasi manusia yang dibekukan, sehingga tidak ditambahkan ke denominator akurasi atau training.

## Regresi dan verifikasi

- 885 tes backend/evaluasi dan 25 subtests lulus, termasuk 85 tes Maryland baru; 38 tes kontrak browser lulus. Kontrak browser memeriksa alur produk, bukan akurasi OCR foto.
- Ruff/format, ESLint, TypeScript, build production dan pemeriksaan OpenAPI lulus.
- OCR aktual pada 45 input sintetis lama tetap 375/377 field benar dan 38/45 dokumen lengkap termasuk alamat. Supplement tiga kartu tetap 58/58 field dan 3/3 dokumen. [Paired45](followup/maryland-rows-paired-main45.json), [paired supplement](followup/maryland-rows-paired-attributes3.json).
- Tidak ada regresi dokumen pada kedua cohort. Foto nyata dengan ground truth manusia tetap 0; yurisdiksi tervalidasi tetap 0. Contoh pengguna di atas terpisah dari skor sintetis.

[Matriks wilayah](../coverage/jurisdiction-matrix.md) terikat pada source dan hasil final perubahan ini. Reproduksi coverage menggunakan `artifacts/private/maryland-row-fallback/coverage-evidence-final.json`; lihat [panduan coverage](../coverage/README.md). Gambar asli, output per dokumen, manifest izin dan snapshot source tetap privat.
