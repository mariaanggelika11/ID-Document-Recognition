# User stories dan acceptance criteria

| Story | Prioritas | Acceptance criteria |
|---|---|---|
| US01 Operator mengunggah front untuk mengurangi pengetikan | MUST HAVE | JPEG/PNG/WebP valid terlihat di preview; tipe salah dan ukuran berlebih tidak diproses |
| US02 Operator memakai kamera ponsel | MUST HAVE | Akses diminta saat tombol kamera; guide terlihat; capture/retake bekerja; denial punya fallback upload |
| US03 Operator memindai dengan engine nyata | MUST HAVE | Scan memanggil backend; field berdasarkan evidence; engine unavailable memberikan error, tanpa JSON contoh |
| US04 Operator mengetahui field meragukan | MUST HAVE | Missing/invalid/low association ditandai; status hasil tidak menyatakan selesai bila field kritis belum beres |
| US05 Operator memperbaiki hasil | MUST HAVE | Koreksi direvalidasi; source user dan nilai awal terpelihara; invalid correction tidak menjadi extracted |
| US06 Operator mengirim JSON ke sistem administrasi | MUST HAVE | Copy/download adalah hasil sesi aktual dengan string/null yang sesuai; reset menghapus sesi UI |
| US07 Integrator memanggil API | MUST HAVE | OpenAPI tersedia; key diperlukan saat dikonfigurasi; endpoint kompatibilitas tidak mengubah kontrak |
| US08 Pengelola menilai cakupan | MUST HAVE | 51 registry entries; unknown tidak dipaksa menjadi state; tak ada klaim layout tervalidasi tanpa data |
| US09 Kurator mengukur regresi | MUST HAVE | Manifest berizin, split terpisah, laporan per kategori/state/layout dan jumlah sampel, zero denominator null |
| US10 Pemilik keamanan membatasi PII | MUST HAVE | Tidak ada default persistensi; credential server-only; error tidak menampilkan payload/traceback |
| US11 Tim ML menambah desain pilot | SHOULD HAVE | Profil baru memiliki sumber, versi, keterbatasan, sample count dan regression suite |
| US12 Pelanggan memperoleh billing/dashboard tenant | COULD HAVE | Hanya setelah reliability dan kebutuhan komersial disetujui; belum implementasi |

Uji penerimaan harus membedakan mock engine pada integrasi, fixture metrik buatan, dan inference nyata. Ketiganya menjawab pertanyaan berbeda dan tidak saling menggantikan.
