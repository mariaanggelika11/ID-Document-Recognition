# Strategi dataset

Belum ada dataset nyata berizin dalam workspace. Fixture metrik dan dokumen smoke sintetis hanya menguji engineering; keduanya tidak mewakili variasi desain resmi.

Akuisisi pilot memakai consent-based samples atau dataset dengan lisensi penggunaan komersial dan evaluasi yang diperiksa. Jangan scrape foto driver license di internet. Catat penerbit, desain/generasi, horizontal/vertical, REAL ID/standard/CDL bila benar-benar diketahui, perangkat, pencahayaan, blur, glare, crop dan exposure. Lisensi dataset tidak selalu mencakup penggunaan identitas orang yang tergambar; review kedua aspek.

Prioritas awal CA/TX/FL/NY/WA/IL/GA/PA/AZ/MA hanya daftar kandidat. Pilih state berdasarkan data yang sah dan keragaman layout, bukan nama yang mudah dikenali. Minimum jumlah sampel per desain ditetapkan dengan analisis risiko dan lebar confidence interval, bukan angka arbitrer untuk menyatakan support.

Pisahkan identitas, foto berulang dan turunan template antar split. Label dua anotator untuk field kritis, adjudikasi perbedaan, dan simpan annotation policy. Data train tidak boleh muncul sebagai test melalui augmentasi. Set label parser sintetis yang ditulis developer bukan holdout independen.

Gunakan [manifest schema](../../evaluation/manifest.schema.json), [annotation guide](../../evaluation/ANNOTATION_GUIDELINES.md) dan evaluator lokal. Dataset dan hasil mentah berada di storage privat di luar Git; akses minimum, retensi tertulis, penghapusan semua turunan saat consent ditarik. Output agregat harus ditinjau agar kelompok kecil tidak mengungkap subjek.
