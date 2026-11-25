# Software Requirements Specification

Sistem terdiri dari Next.js/TypeScript untuk akuisisi dan review, proxy server untuk key, FastAPI/Pydantic untuk transport/schema, PaddleOCR untuk teks/kotak, serta OpenCV/Pillow untuk gambar. Tidak diperlukan database untuk sesi ekstraksi.

| ID | Spesifikasi | Verifikasi |
|---|---|---|
| SR01 | Input multipart `file`; JPEG/PNG/WebP maksimum default 10 MiB; decode harus sesuai konten | Tes input API dan decode |
| SR02 | Field memiliki value/raw/source/status/evidence; nilai tak terbaca null | Tes schema dan parser |
| SR03 | License number string, leading zero dipertahankan | Tes parser dan fixture evaluasi |
| SR04 | Tanggal ISO hanya bila interpretasi jelas; DOB/issue/expiry konsisten | Tes normalisasi dan business rules |
| SR05 | Engine unavailable tidak boleh mengaktifkan jalur dummy | Tes dependency unavailable + real smoke terpisah |
| SR06 | CPU inference tidak memblokir event loop; concurrency/timeout konfigurabel | Tes service dan operasi terbatas |
| SR07 | API key tidak masuk bundle browser; produksi backend memerlukan key | Tes auth, review konfigurasi |
| SR08 | PII tidak ditulis ke database/log aplikasi; session ada di memori browser/server | Review alur data dan uji error |
| SR09 | API mengembalikan safe error code/request ID dan status HTTP | Tes kontrak |
| SR10 | Metrik tidak mencampur synthetic dan real; denominator nol null | Tes evaluation stdlib |
| SR11 | Mobile tidak horizontal overflow; label/focus/status accessible | Build, E2E/audit manual bila tersedia |

Target nonfungsional yang belum terukur: p95 waktu end-to-end 15 detik pada mesin pilot yang didefinisikan, usability task completion 95%, dan exact-match field kritis 99% pada subset high-quality layout pilot. Angka ini hipotesis perencanaan. Benchmark harus menyebut CPU/RAM, versi model, ukuran gambar, concurrency dan ukuran sampel sebelum target diterima atau diubah.

Batasan teknis: model download pertama memerlukan jaringan; dukungan wheel tergantung OS/arsitektur/Python; GPU tidak diasumsikan; timeout thread tidak dapat menjamin pembatalan operasi native. Deployment produksi memerlukan isolasi proses, batas sumber daya, TLS dan autentikasi operator yang dibahas dalam dokumentasi keamanan.
