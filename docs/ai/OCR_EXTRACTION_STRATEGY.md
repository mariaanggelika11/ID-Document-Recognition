# Strategi ekstraksi

Pipeline memisahkan image decoding/quality, kontur/perspektif, OCR adapter, classification, layout selection, extraction, normalization, validation, dan review. Source image hanya dipertahankan sementara; koordinat evidence harus berada pada sistem koordinat yang cocok dengan preview frontend.

Extractor generic mengenali alias label, nilai inline atau tetangga spasial dan tipe field yang diharapkan. Regex memvalidasi candidate, sementara bounding box membantu memilih hubungan label/nilai. Alias generik tidak dianggap spesifikasi layout DMV. Ambiguitas tidak diisi dengan nilai yang terlihat masuk akal. Unlabeled name tidak dipecah diam-diam menjadi given/family name.

Jurisdiction classifier mencari nama state yang relevan pada header dan melaporkan alternatif/unknown. State pada alamat tidak menjadi bukti penerbit. Header matching merupakan heuristik yang masih memerlukan validasi, bukan classifier dokumen terlatih. Non-driver state ID dan gambar dengan judul mirip dapat menghasilkan false positive; business flow harus mempertahankan review.

Profil di `backend/profiles/{jurisdiction}/{version}.yaml` dapat menambah alias, regions, orientasi, versi dan keterbatasan. Fallback sekarang `generic/front-v1.yaml`; tidak ada profil desain state tervalidasi. Tidak dibuat koordinat kartu resmi tanpa sumber dan sampel berizin. Beberapa generasi profil dapat hidup bersamaan; versi baru tidak menolak kartu lama secara otomatis.

Normalisasi mempertahankan raw dan string license number; tanggal yang tak dapat dipastikan menjadi invalid/review/null. `confidence` kebenaran nullable; `ocr_confidence` dan `association_confidence` hanya skor mentah yang belum dikalibrasi. Koreksi manual mengubah source menjadi user dan memicu validasi ulang. Rules tidak mengakses DMV atau menilai keaslian.

Belum diimplementasi: detector REAL ID star yang tervalidasi, model layout terlatih, segmentasi dokumen berbasis neural detector, benchmark auto orientation pada semua jenis capture, dan model fraud. Lihat [limitations](MODEL_LIMITATIONS.md).
