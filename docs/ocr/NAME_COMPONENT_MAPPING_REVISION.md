# Pemetaan Full name ke Given names

Revisi 28 November 2026 menanggapi laporan Last name terisi tetapi First/Given names kosong, dengan klarifikasi bahwa nama lengkap tersedia di Full name. Foto gagal dari pihak pelapor belum diberikan; reproduksi memakai specimen buatan tanpa portrait.

## Temuan dan perubahan

Sebelumnya, Full name dan Last name dapat sama-sama benar tanpa menghasilkan Given names. Ada juga dua masalah terpisah: Full name yang berisi surname saja memenuhi dua slot nama, dan kelanjutan blok nama bisa mengambil caption dari baris berikutnya.

Sekarang batas nama keluarga yang sudah terbaca dicocokkan sebagai kata utuh di awal atau akhir Full name. Sisa teks dipertahankan sebagai satu rangkaian Given names, dengan status review serta evidence/provenance kedua kolom. First/middle tidak dipecah. Full name asli tidak diganti. Surname substring, posisi tengah, alternatif batas yang berbeda, suffix/koma ambigu, dan konflik karakter antar-model tidak dipakai untuk mengisi komponen.

Full name yang hanya mengulang surname tidak menutupi kebutuhan Given/First names dan dapat memicu pembacaan ulang yang sudah dibatasi. Kelanjutan nama inline memerlukan jarak baris yang lebih rapat agar caption terpisah tidak terserap. Koreksi manual pada sumber nama meminta review komponen yang berasal dari versi sebelumnya.

## OCR lokal sebelum dan sesudah

Gambar, parameter dan model tetap sama; anotasi hanya dipakai sesudah inference untuk penilaian.

| Kasus buatan | Sebelum | Sesudah |
| --- | --- | --- |
| Full `AMINA NOOR HART`, surname `HART` | Given names kosong | `AMINA NOOR` |
| Full `DE LA CRUZ, ELENA ROSE`, surname `DE LA CRUZ` | Given names kosong | `ELENA ROSE` |
| Full name tanpa surname independen | Caption ikut nama | Full name utuh; komponen tidak ditebak |
| Full name hanya `HART`, surname `HART` | Nama dianggap lengkap | Given/First name tetap ditandai belum terbaca |

Dua kasus pertama mengukur pemulihan nilai nama yang tercetak. Dua kasus terakhir adalah pemeriksaan pemeliharaan data dan kelengkapan, bukan tambahan hitungan akurasi pengenalan nama. Keempat kasus memenuhi ekspektasi setelah revisi.

Regresi OCR nyata pada 24 gambar buatan mencakup enam layout dan kondisi bersih, pencahayaan kamera, perspektif, dan rotasi: 24/24 kasus serta 48/48 field nama sesuai anotasi. Ini bukan benchmark desain resmi seluruh negara bagian atau jaminan semua foto akan terbaca.

## Bukti dan menjalankan ulang

- [Perbandingan OCR dan ringkasan regresi](before-after/name-components-comparison.json).
- [Pemeriksaan browser dengan OCR asli](before-after/name-components-live-browser.json): API, hasil utama, JSON, serta signed review mempertahankan Full name.
- [Screenshot specimen buatan](../ui-ux/name-components-result.png).
- Tes backend dan kontrak UI mencakup surname majemuk, Unicode, substring, konflik model, data lama dari pembacaan sebelumnya, koreksi manual, dan nama yang belum dapat dipisahkan.

```sh
.venv/bin/python backend/scripts/check_name_mapping.py --report /tmp/name-mapping.json
.venv/bin/python backend/scripts/check_robustness.py --reuse-fixtures --report /tmp/name-regression.json
.venv/bin/python -m pytest -c backend/pyproject.toml backend/tests -q
npm --prefix frontend run test:e2e
```

`check_name_mapping.py` membuat empat gambar sintetis di direktori sementara. Tidak ada foto identitas asli atau layanan inference eksternal yang diperlukan. Komponen nama dari Full name saja tetap memerlukan bukti batas/order tambahan; pemisahan berdasarkan jumlah kata atau kebiasaan nama tidak dilakukan.
