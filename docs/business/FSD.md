# Functional Specification

Referensi kebutuhan: [PRD](PRD.md). Kontrak wire: [backend/CONTRACT.md](../../backend/CONTRACT.md).

Alur upload dimulai tanpa meminta kamera. File lokal dicek tipe dan ukuran, lalu preview dapat diganti atau dihapus. Menekan Scan mengirim multipart ke proxy same-origin yang menambahkan key server-side. Tidak ada progress persentase karena endpoint sinkron tidak melaporkan kemajuan granular. Pembatalan klien menghentikan penantian; pekerjaan native server yang sedang berjalan mungkin tetap harus selesai.

Backend mendecode image dengan batas pixel, menilai kualitas, mencoba kontur/perspektif, menjalankan OCR, memetakan kotak kembali ke koordinat preview, mengasosiasikan label dengan nilai dan menormalisasi. Kualitas heuristik mengeluarkan peringatan konservatif; bukan bukti bahwa kartu palsu. Tidak adanya kontur tidak cukup untuk menolak foto.

Jurisdiction classifier mempertimbangkan teks header. Alamat yang mengandung kode state tidak cukup. Profil generic adalah fallback tak tervalidasi; generasi kartu tidak dapat dipastikan tanpa profil berbukti. Hasil berisi `fields`, `evidence`, `quality`, `layout`, `warnings`, `validation`, `processing` dan `requires_review`.

Operator mengedit nilai, lalu endpoint review memvalidasi ulang. Field `source: user`, raw evidence, dan nilai awal membedakan koreksi dari ekstraksi. Endpoint stateless tidak menciptakan audit trail yang tahan manipulasi. Ekspor mencerminkan hasil terakhir yang telah disimpan/revalidasi; bukti OCR juga dapat mengandung PII.

| Kondisi | Respons fungsional |
|---|---|
| Tipe tidak didukung/isi bukan gambar | Error aman, pilih JPEG/PNG/WebP |
| Terlalu besar/resolusi melampaui batas | Error aman, unggah ukuran yang sesuai |
| Buram/gelap/glare terindikasi | Peringatan kualitas dan recapture |
| Engine tidak terpasang/model gagal | 503, tidak memberikan field palsu |
| Tidak ada bukti license/hasil parsial | Unknown/needs_review, bukan keberhasilan penuh |
| Nilai tanggal ambigu/tidak valid | Pertahankan raw, null/invalid dan review |
| Izin kamera ditolak | Jelaskan pengaturan izin dan gunakan upload |
| Timeout/rate limit/busy | Pesan retry; tanpa membuka detail traceback |
