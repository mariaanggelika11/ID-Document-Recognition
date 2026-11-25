# Business Requirements Document

Tanggal baseline: 24 November 2026. Produk: workspace OCR front US Driver's License untuk operator onboarding dan integrator internal.

Masalah bisnis awal adalah pengetikan ulang data dari foto kartu. Operator perlu memperoleh data terstruktur sambil mengetahui field yang tidak terbaca. Nilai produk berasal dari berkurangnya ketikan dan kesalahan transkripsi; tidak ada dasar untuk menjanjikan pemeriksaan identitas, keaslian, atau status DMV.

Pemilik proses adalah tim onboarding; pengguna utama adalah operator; penerima JSON adalah sistem administrasi; pemilik keamanan menyetujui lingkungan pemrosesan dan retensi; kurator dataset menyetujui bukti cakupan. Sponsor menentukan risiko field yang salah. Penggunaan konsumen eksternal dan multi-tenant belum menjadi kebutuhan terkonfirmasi.

Hasil bisnis yang diusulkan untuk pilot: ukur median waktu input manual sebelum/sesudah, persentase field yang dikoreksi, persentase eskalasi review, dan jumlah nilai salah yang diteruskan. Baseline operasional belum tersedia. Target akurasi 99% pada field kritis adalah usulan untuk subset layout dengan data memadai, bukan hasil yang telah dicapai.

| ID | Prioritas | Kebutuhan | Bukti penerimaan |
|---|---|---|---|
| B01 | MUST HAVE | Capture/upload sisi depan dan OCR nyata | Foto sintetis diproses engine aktual; bukan respons contoh |
| B02 | MUST HAVE | Ekstraksi, bukti, validasi dan review | Field kosong/meragukan tereskalasi, koreksi tercatat |
| B03 | MUST HAVE | JSON dan REST API | Kontrak typed dan ekspor sesuai hasil sesi |
| B04 | MUST HAVE | Privasi dan kegagalan aman | Tanpa persistensi PII default; akses produksi terkendali |
| B05 | MUST HAVE | Cakupan terukur | Matriks 51 yurisdiksi dan evaluasi terpisah synthetic/real |
| B06 | SHOULD HAVE | Profil layout pilot | Hanya setelah contoh berizin tersedia |
| B07 | COULD HAVE | Produk komersial multi-tenant | Keputusan investasi sesudah pilot akurasi/biaya |
| B08 | OUT OF SCOPE | Fraud/DMV/biometrik | Tidak ditampilkan sebagai kemampuan OCR |

Keputusan investasi berikutnya bergantung pada data berizin, waktu CPU, persentase review dan biaya per dokumen. Mengurangi ketergantungan vendor tidak menghilangkan biaya model, lisensi, monitoring, anotasi, dan review manusia. Lihat [risiko](RISK_REGISTER.md) dan [roadmap](PRODUCT_ROADMAP.md).
