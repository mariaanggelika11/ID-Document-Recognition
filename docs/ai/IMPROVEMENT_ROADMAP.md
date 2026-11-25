# Roadmap peningkatan AI

1. Tetapkan dataset pilot berizin beserta desain/generasi dan anotasi adjudicated; ukur baseline sebelum mengubah threshold.
2. Buat error taxonomy: OCR character, missing line, wrong label association, state ambiguity, date ambiguity, unsupported document dan quality failure. Tinjau field kritis lebih dulu.
3. Tambahkan profil desain versioned dari sumber sah, spatial regions yang dibuktikan dan negative tests. Simpan generic fallback; jangan paksa state unknown.
4. Banding preprocessing on/off dan orientation pada dataset yang sama. Ambang blur/exposure/glare diterima hanya bila outcome dan false rejection terukur.
5. Ukur CPU latency/memori dan concurrency; perbaiki bottleneck dengan resize/model ringan sebelum membeli GPU. Isolasi inference proses sebelum pilot volume.
6. Kalibrasi review threshold pada validation split dan ukur false acceptance pada untouched test. Raw OCR confidence tetap dipisahkan dari field correctness.
7. Uji layout model atau VLM lokal hanya setelah baseline; syaratnya grounding setiap nilai, output schema, null abstention, prompt-injection tests, lisensi dan privacy review. Jangan mengirim PII ke SaaS sebagai fallback otomatis.
8. Ekspansi 51 yurisdiksi per desain/varian berdasarkan bukti; refresh regression ketika model atau profil berubah. Pantau drift menggunakan metadata non-PII dan feedback berizin.

Pemilihan model mengikuti nilai bisnis, biaya anotasi/hardware/review, privasi dan maintenance. Tidak ada timeline atau peningkatan persentase yang dijanjikan sebelum eksperimen dijalankan.
