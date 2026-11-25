# Analisis akar masalah OCR Maryland

Tanggal: 24 November 2026. Analisis ini memakai file WEBP asli yang ditemukan di Downloads, sesuai basename pada screenshot pengguna, **1174 × 660, 86.022 byte**. Gambar tidak diunduh dari layanan lain, tidak dikirim ke API AI eksternal, dan tidak disalin ke repository. Nilai SAMPLE/JOHN DOE/EXAMPLE pada contoh bukan dataset kartu nyata representatif.

## Bukti reproduksi sebelum perubahan

Source backend dan profil lama disalin ke direktori sementara tanpa `.env` sebelum diubah. PaddleOCR lokal yang sama membaca **35 token**, termasuk `MD-12345678901`, `JOHN DOE`, `05/25/1990`, `10/01/2033`, dan `10/01/2025`. Hasil lama persis mereproduksi **5 field terisi**: last name SAMPLE, full name ST yang salah, street tanpa trailer 1000, height M yang salah, dan endorsements berisi Date of issue yang salah. [Ringkasan sebelum](before-after/maryland-before-summary.json) berasal dari eksekusi tersebut, bukan dari perkiraan screenshot.

## Titik kehilangan data

| Lapisan | Temuan aktual | Akibat |
|---|---|---|
| Upload/proxy/decode | Konten WEBP didekode dengan benar; ukuran 1174 × 660 dipertahankan | Bukan penyebab field kosong |
| Preprocessing | Contour tidak terkonfirmasi; gambar tetap diteruskan; tidak ada warp/resize pada contoh asli | Tidak ada kehilangan angka akibat transformasi pada kasus ini |
| OCR recognition | Nilai utama terbaca; label DOB menjadi `Dage of bir`, Sex menjadi `Se`; street terpisah dari `1000`, city berbentuk `ANYTOWN MD20650` | Recognition bukan sempurna, tetapi bukti cukup tersedia untuk field utama |
| Alias/parser | Profil generik tidak memiliki Customer identifier, Given names, Date of issue, Date of exp yang utuh | Identifier/given names/issue tidak dipetakan |
| Label lemah | Alias NAME cocok di tengah street `EXAMPLE NAME ST` | Salah mengisi full_name=ST |
| Geometri | Kotak height/weight sedikit overlap vertikal dengan kotak label; aturan lama mensyaratkan value sepenuhnya di bawah | Nilai benar ditolak; tetangga M malah dipilih sebagai height |
| Tipe kandidat | Semua string tetangga dianggap kandidat tanpa validator field yang memadai | Height=M dan endorsements=Date of issue diterima |
| Tanggal | `normalize_date` mengosongkan 10/01 bila day/month keduanya ≤12 tanpa memakai scope US Driver License | Expiration yang raw-nya terbaca menjadi null/invalid |
| Address grouping | Tidak menggabungkan fragmen satu baris; regex menuntut spasi state/ZIP | Trailer 1000 dan city/state/ZIP hilang |
| API/frontend | `fields[key].value` diteruskan langsung ke input; tidak ada mismatch snake_case/camelCase | Frontend menampilkan null dari backend; raw date yang ada juga kurang terlihat |

## Perbaikan yang dibuktikan

Modul `extraction/tokens.py`, `labels.py`, `candidates.py` dan `spatial.py` memisahkan grouping, label matching, kandidat bertipe dan ranking. Fuzzy matching dibatasi pada label; angka/huruf di nama dan identifier tidak diganti global. Label yang terfragmentasi dapat digabung, overlap bbox kecil diperbolehkan dengan penjagaan kolom dan tipe nilai, serta label lemah NAME dibatasi ke posisi label yang masuk akal.

`given_names` mempertahankan JOHN DOE utuh. Normalisasi tanggal menggunakan konteks **MDY untuk US_DRIVER_LICENSE**, menyimpan raw dan sumber konteks; UNKNOWN tanpa konteks tetap unresolved jika ambigu. Perbaikan separator berlaku hanya pada kandidat tanggal lengkap dan diverifikasi kalender. Tinggi `5-10"` dinormalisasi menjadi `5'10"` hanya pada field height, dengan raw tetap tersedia.

Hasil gambar asli menjadi **14 field terisi**, dengan seluruh **13 nilai terlihat yang dianotasi** cocok, plus first/middle name tetap null sesuai bukti. Class B berasal dari label Classifications pada gambar asli, bukan dari indikator DL. Restrictions tetap null pada contoh asli karena OCR tidak menghasilkan label/value yang andal; tidak diisi berdasarkan tebakan posisi. [Ringkasan sesudah](before-after/maryland-after-summary.json) dan [regresi gambar nyata](before-after/actual-regression.json) memuat bukti aktual.

## Preprocessing dan model

Engine tetap PaddleOCR 3.7.0 / PaddleX 3.7.2 / Paddle 3.0.0 dengan detector PP-OCRv5_mobile_det dan recognizer en_PP-OCRv4_mobile_rec. Tidak ada model baru atau perubahan default tanpa benchmark.

Pada sumber yang sama, original, upscale 1,5× dan sharpening ringan masing-masing cocok **13/13** field terlihat setelah parser diperbaiki. CLAHE hanya **11/13**, merusak digit awal street dan kehilangan sex. Karena tidak ada perbaikan nilai pada varian global lain, alur default mempertahankan gambar asli. [Perbandingan](before-after/preprocessing-comparison.json) merekam waktu dan mismatch; ini pengukuran satu contoh, bukan benchmark negara bagian.

Satu fixture sintetis mengungkap karakter Restrictions T terbaca 1 dengan skor 0,283. Reread crop berpadded dari piksel yang sama membaca T dengan skor 0,994. Refinement sekarang dibatasi ke maksimal dua atribut pendek dengan label kuat, skor awal rendah dan bbox yang sama. Nilai baru harus benar-benar dibaca ulang, lebih kuat, dan bertumpang tindih dengan token awal. Token awal tetap disimpan; perbedaan tetap memerlukan review. Tidak ada aturan mengganti 1→T.

## Batas diagnosis

Profil tetap generik, tanpa koordinat Maryland atau identifier hardcoded. Tidak ada klaim cakupan desain resmi, autentisitas, status DMV atau akurasi seluruh AS. Hasil ini membuktikan perbaikan pada contoh yang sama dan dua layout sintetis, bukan validasi nationwide.
