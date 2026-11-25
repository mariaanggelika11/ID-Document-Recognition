# Test plan

Lapisan unit memakai gambar sintetis dan evidence buatan untuk memverifikasi fungsi deterministik. Integration tests boleh menginjeksi engine test untuk transport/auth/error/schema; test injection tidak tersedia sebagai fallback production. Real-inference smoke terpisah memerlukan paket, bobot dan hardware yang didukung. Browser E2E memverifikasi akuisisi/review/export terhadap kontrak, dengan real backend bila environment memungkinkan.

Prioritas utama: false acceptance pada field kritis, leading zero, tanggal ambigu, state dari alamat, malformed/oversized/decompression input, engine unavailable, timeout/concurrency, koreksi kehilangan raw provenance, dan ekspor data yang belum disimpan. Error responses/logs diperiksa agar payload PII tidak tampil.

Run ringan: backend pytest, frontend typecheck/build dan evaluasi unittest. CI sebaiknya tidak mengunduh bobot besar pada setiap perubahan ringan. Inference/model-version change memerlukan job khusus dan benchmark holdout yang disetujui. Dependency audit bukan pengganti review deployment.

Tidak ada real dataset di repo. Authorized-real acceptance, device camera/permission, screen reader, contrast/focus, HTTPS/auth reverse proxy, resource exhaustion dan security assessment perlu bukti terpisah. Status eksekusi tercatat di [TEST_RESULTS](TEST_RESULTS.md).
