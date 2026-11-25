# Release checklist

Status produk: fondasi development, bukan production validated. Tidak ada auto-deploy publik pada workflow CI.

1. Jalankan typecheck/build/lint, unit/API/security smoke tests dan browser tests.
2. Uji inferensi nyata pada host dan model yang akan dirilis; catat versi, hash model, hardware dan latensi.
3. Evaluasi data berizin terpisah per yurisdiksi/layout; semua klaim pemasaran harus sesuai bukti.
4. Tutup seluruh gate `docs/security/SECURE_DEPLOYMENT_CHECKLIST.md`.
5. Jalankan vulnerability scan dan secret scan; triage hasil, jangan menonaktifkan gate hanya agar hijau.
6. Jalankan Docker build/health, cold-start/download-free readiness, batas beban dan timeout di staging.
7. Validasi kamera, retake, rotasi, overlay, koreksi dan ekspor pada mobile nyata.
8. Rekam source SHA, image digest, model checksums, env nonsecret dan laporan tes.
9. Latih operator: OCR bukan verifikasi identitas; review diperlukan jika data kurang jelas.
10. Rehearse rollback dan drain, tetapkan owner insiden dan retensi.

Target pilot harus disepakati sebelum pengukuran. Contoh target usulan: exact match critical fields 99% pada layout pilot berkualitas baik; target ini belum dicapai dan tidak berlaku untuk seluruh AS. Ukur kualitas capture tak terkendali secara terpisah.
