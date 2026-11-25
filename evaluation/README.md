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

Laporan agregat memisahkan `synthetic` dan `authorized_real`, lalu memecah per yurisdiksi dan layout. `jurisdiction: UNKNOWN` mendukung negative samples dengan expected issuing jurisdiction null; expected `document_type` opsional mengukur klasifikasi dan ikut menentukan full-document match. Tidak ada nilai field, teks OCR, path sumber, atau referensi persetujuan dalam laporan. Nilai penyebut nol adalah `null`. Jangan menafsirkan interval Wilson per field sebagai interval independen antarorang: field dalam dokumen dan beberapa foto orang yang sama berkorelasi. Untuk keputusan rilis gunakan bootstrap per subject pada dataset cukup besar sebagai pengembangan berikutnya.

`duration_ms` adalah waktu server dari kontrak OCR; runner juga mencatat `client_duration_ms`. RAM/CPU/GPU dilaporkan hanya bila prediksi benar-benar menyertakan pengukuran yang sesuai. Saat ini backend tidak menjanjikan metrik sumber daya tersebut, sehingga kolom akan `null`. ECE 10 bin adalah diagnostik untuk skor mentah; tidak membuat skor terkalibrasi.
