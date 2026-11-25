# Model evaluation

Command yang dapat diulang dan baseline formula tersedia di [evaluation/README.md](../../evaluation/README.md). Tidak ada angka akurasi OCR nyata yang dapat disimpulkan dari `evaluation/fixtures/metric-baseline.json`: artefak tersebut menghitung contoh buatan dengan kesalahan sengaja.

| Metrik | Definisi penyebut dan interpretasi |
|---|---|
| CER / WER | Total edit distance dibagi total karakter/kata referensi teranotasi; CER mempertahankan whitespace/case, WER split whitespace |
| Field exact match | Nilai prediksi sama persis string/null canonical, per field teranotasi |
| Critical exact match | Gabungan license number, first name, last name, DOB, expiry yang dianotasi, termasuk null |
| Critical visible exact match | Hanya field kritis dengan expected non-null; gunakan ukuran ini untuk target pembacaan field terlihat agar missing yang benar tidak menggelembungkan angka |
| Full-document exact match | Semua field teranotasi dan state bila dianotasi cocok; API error gagal |
| Jurisdiction exact match | Kode penerbit sama; unresolved benar hanya bila expected memang null |
| Document type exact match | Bila dianotasi, bandingkan US_DRIVER_LICENSE atau UNKNOWN; negative samples tetap berada di denominator |
| Missing-field detection | Truth null yang diprediksi value null dengan status missing; dibagi semua truth null |
| Incorrect-value acceptance | Nilai non-null salah yang diberi field status extracted; dibagi semua nilai non-null salah |
| Automatic document error | Dokumen otomatis tanpa review yang punya kesalahan field/state; dibagi dokumen tanpa review |
| Manual-review rate | Requires_review true; hilangnya flag/error ditangani konservatif sebagai review |
| Latency | p50/p95/max `processing.duration_ms`, sample count; client_duration_ms terpisah di raw runner |
| CPU/RAM/GPU | Opsional, hanya dari pengukuran tersuplai; absent menjadi null, bukan nol |
| ECE diagnostic | 10 bin dari field confidence bila tersedia; bukan bukti kalibrasi dan bukan raw OCR score |

Setiap proporsi mencantumkan numerator, denominator dan 95% Wilson interval. Nol sampel menghasilkan null. Field dalam satu dokumen berkorelasi; jangan menafsirkan pooled field CI sebagai klaim independen. Pilot berskala cukup membutuhkan interval/bootstrapping per subject dan stratifikasi kondisi capture.

Laporan dipartisi synthetic/authorized_real, kemudian state/layout. API failure tetap di denominator agar angka tidak menjadi bias survivor. Manual corrections ditolak evaluator; evaluasi menilai mesin sebelum manusia. Manifest memerlukan authorization reference untuk real samples dan memeriksa group leakage dalam manifest. Kurator tetap memeriksa izin, label quality, leakage lintas manifest dan representativeness.

Proposed gate: 99% exact match selected critical fields pada high-quality supported pilot layouts, zero unreviewed critical error pada acceptance set yang disepakati, serta target latency setelah hardware ditentukan. Ini target, belum hasil. Nilai rata-rata nasional tidak menggantikan minimum per desain dan laporan false acceptance.
