# Evaluasi yang dapat diulang

Alat ini mengukur prediksi yang benar-benar tersedia, tanpa mengunduh dataset atau mengirim dokumen ke layanan AI eksternal. Modul memakai Python standard library; model OCR tidak diperlukan untuk menghitung metrik.

```sh
python3 -m unittest discover -s evaluation/tests -v
python3 -m evaluation.evaluate evaluation/fixtures/manifest.json --output evaluation/fixtures/metric-baseline.json
```

Fixture bawaan berisi **prediksi buatan untuk menguji rumus metrik**, termasuk nilai salah yang sengaja diterima. Ini bukan hasil inference, bukan replika desain resmi, dan bukan benchmark akurasi OCR California atau Texas. `evaluation_kind: metric_fixture_only` ikut ditulis dalam laporan.

Untuk dataset berizin, simpan di direktori privat di luar repository. Ikuti [manifest.schema.json](manifest.schema.json) dan [panduan anotasi](ANNOTATION_GUIDELINES.md). Setiap sampel merujuk gambar, anotasi dan lokasi prediksi; `source_authorization` adalah referensi bukti izin internal, bukan salinan persetujuan berisi PII.

```sh
# Set OCR_API_KEY to the backend service key without committing or printing it.
python3 -m evaluation.run_inference /private/dataset/manifest.json
python3 -m evaluation.evaluate /private/dataset/manifest.json --output /private/reports/baseline.json
```

Runner hanya menerima endpoint loopback dan menyimpan hasil mentah ke lokasi `prediction_path` di dataset privat. Prediksi tetap mengandung PII dan perlu kebijakan retensi tersendiri. Tidak ada upload otomatis ke pihak ketiga. Respons gagal dihitung sebagai kegagalan, bukan dibuang. Jangan jalankan dengan fixture metrik karena fixture tersebut tidak memiliki `image_path`.

Laporan agregat memisahkan `synthetic` dan `authorized_real`, lalu memecah per yurisdiksi dan layout. `jurisdiction: UNKNOWN` mendukung negative samples dengan expected issuing jurisdiction null; expected `document_type` opsional mengukur klasifikasi dan ikut menentukan full-document match. Tidak ada nilai field, teks OCR, path sumber, atau referensi persetujuan dalam laporan. Nilai penyebut nol adalah `null`. Jangan menafsirkan interval Wilson per field sebagai interval independen antarorang: field dalam dokumen dan beberapa foto orang yang sama berkorelasi. Critical-document metrics memakai interval per subject seperti dijelaskan di bawah.

`duration_ms` adalah waktu server dari kontrak OCR; runner juga mencatat `client_duration_ms`. RAM/CPU/GPU dilaporkan hanya bila prediksi benar-benar menyertakan pengukuran yang sesuai. Saat ini backend tidak menjanjikan metrik sumber daya tersebut, sehingga kolom akan `null`. ECE 10 bin adalah diagnostik untuk skor mentah; tidak membuat skor terkalibrasi.

## Kontrak target otomatisasi 99%

Report schema `1.1` menambahkan `critical_document.automatic_accuracy` sebagai metrik target. Penyebutnya **semua positive license yang dianotasi manusia `readability: readable` sebelum inference**. Satu dokumen berhasil hanya bila nomor license, first/given sesuai kontrak, family name, DOB, dan issuing state semuanya benar, respons `completed`, dan tidak ada review, recapture, atau timeout. `full_name` tidak menggantikan komponen nama yang kosong. Expiry dan field tambahan tetap dinilai terpisah.

Anotasi `expected.document_type: US_DRIVER_LICENSE` dan `expected.field_visibility` harus mencakup kelima slot kritis. Setiap slot `readable` memerlukan truth string; `not_printed`/`unreadable` memerlukan null. Issuing state harus readable. Slot nama ditentukan `expected.given_name_field: first_name|given_names`, atau dipilih dari truth given_names sebelum first_name bila selector tidak ditulis. Selector tidak pernah dipilih berdasarkan prediksi. Dokumen readable dengan anotasi kritis belum lengkap tetap masuk penyebut sebagai kegagalan yang belum dapat dibuktikan benar; jumlahnya ada di `incomplete_annotation_count`. Jika keterbacaan tidak dianotasi, metrik target bernilai null.

Metrik yang dibedakan:

- `critical_document.exact_match`: kelima slot benar sekaligus, tanpa mensyaratkan penerimaan otomatis. Partial response yang mencapai deadline masih dapat memiliki string yang benar; `automatic_accuracy` tetap gagal.
- `critical_document.automatic_acceptance_precision`: critical outcomes benar tanpa review di antara semua respons yang secara eksplisit diterima otomatis. Accepted dengan anotasi tidak lengkap dihitung belum terbukti benar; `scorable_automatic_acceptance_precision` adalah diagnostik subset yang dianotasi lengkap.
- `automatic_acceptance_coverage`: completed tanpa top-level review atau failure dibagi semua input. Ketidaksesuaian field review/recapture dengan top-level acceptance dicatat di `outcome_rates.inconsistent_automatic_acceptance_count` dan tidak menjadi sukses otomatisasi.
- `printed_field_exact_match_by_field` dan `printed_field_exact_match`: hanya truth string tercetak; null yang dipertahankan tidak menaikkan akurasi ekstraksi. `field_exact_match`, `critical_field_exact_match` (legacy, memasukkan expiry), dan `full_document_exact_match` dipertahankan untuk perbandingan lama.
- `outcome_rates`: field tercetak kosong, dokumen kosong/parsial, review, recapture, timeout, dan failure. Kategori dapat tumpang tindih. Runner mempertahankan timeout/HTTP failure/transport failure/invalid response sebagai satu outcome per request, tidak membuangnya.
- `high_confidence_automatic_field_error`: kesalahan field accepted dengan raw confidence minimal 0.95. Skor tersebut tetap tidak terkalibrasi.

Critical-document CI memakai bootstrap seluruh `subject_group` (2000 resample, seed 0), sehingga crop/foto ulang identitas yang sama tidak menjadi observasi independen. Kurang dari dua group, group hilang, atau outcome bootstrap degenerat menghasilkan CI null. Wilson dokumen disimpan sebagai diagnostik berlabel; bootstrap dataset kecil/development tidak membuktikan batas akurasi populasi atau target rilis.

Report juga memisahkan split, human readability, capture quality, dan fase eksekusi yang terukur `cold`/`warm`/`unknown`. Latensi server, client, dan `processing.stage_timings_ms` mempunyai p50/p95/p99; outcome timeout tetap ada dalam laporan. Latensi server tidak tersedia untuk HTTP failure tanpa respons timing; client timing mencatat request tersebut. Metadata sumber daya hanya dilaporkan jika diukur. Manifest hash melacak anotasi, bukan bukti konfigurasi model sudah dibekukan atau holdout independen.

## Menggunakan output robustness yang benar-benar dijalankan

```sh
# First persist actual machine predictions with backend/scripts/check_robustness.py --predictions-dir.
python3 -m evaluation.adapt_robustness \
  --predictions-dir /private/results \
  --output-manifest /private/evaluation/manifest.json \
  --report /private/evaluation/aggregate.json
```

Adapter membaca 24 fixture authored dari manifest robustness yang ada, menjaga enam identity group, dan memberi split `development`. Ia tidak menjalankan OCR atau menggunakan prediksi untuk memilih anotasi. Lima layout memiliki 20 sampel dengan lima critical slot lengkap; empat kasus VA hanya memiliki truth `full_name`, sehingga komponen nama tetap tidak dianotasi dan tidak dapat menjadi strict critical success. Adapter tidak menebak pemisahan nama atau mengubah komponen tersebut menjadi `not_printed`. `--source-manifest` tersedia untuk salinan manifest yang dibekukan. Hasil sintetis ini tidak memvalidasi cakupan desain kartu nyata atau 50 state/DC.
