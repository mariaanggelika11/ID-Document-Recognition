# Cleanup source — 29 November 2026

Source Python, TypeScript, JavaScript, CSS dan konfigurasi frontend diseragamkan dengan Ruff/Prettier. Cleanup menghapus state, callback, tipe, parameter, konstanta dan jalur kode yang tidak digunakan; batas upload serta konstanta tanggal memakai definisi bersama. Proses klasifikasi dokumen dan pembangunan kandidat label yang berulang disederhanakan. Modul, CLI dan fixture yang masih mempunyai caller tetap dipertahankan.

## Verifikasi

- 800 tes backend/evaluasi dan 25 subtests lulus.
- 36 tes kontrak browser lulus, termasuk capture, crop, cancellation, review dan JSON. Tes ini memeriksa alur produk; bukan ukuran akurasi OCR foto nyata.
- Format check, Ruff, ESLint, TypeScript, build production dan pemeriksaan kontrak OpenAPI lulus.
- [Smoke stack asli](../ocr/followup/code-cleanup-stack.json) memanggil Next → FastAPI → PaddleOCR dan signed review dengan gambar sintetis.

## Regresi OCR aktual

Semua 48 input sintetis lama dijalankan kembali dengan model, konfigurasi dan manifest yang sama. Tidak ada perubahan nilai field, jenis dokumen, issuer atau requires_review pada 48 pasangan hasil. [Ringkasan regresi](../ocr/followup/code-cleanup-regression.json), [paired main45](../ocr/followup/code-cleanup-paired-main45.json) dan [paired attributes3](../ocr/followup/code-cleanup-paired-attributes3.json) memisahkan kedua cohort.

| Cohort sintetis | Field canonical exact, sebelum → sesudah | Dokumen lengkap termasuk alamat, sebelum → sesudah |
| --- | --- | --- |
| main45 | 375/377 → 375/377 | 38/45 → 38/45 |
| attributes3 | 58/58 → 58/58 | 3/3 → 3/3 |

Hasil tersebut memeriksa regresi cleanup; tidak menyatakan peningkatan akurasi foto nyata. Foto nyata berizin dengan anotasi manusia tetap 0, dan wilayah tervalidasi tetap 0. Source sebelum cleanup `ff5077ae2f787fe16558c3a7d39561b8a9c7464fe6ee9af2d0d6657b4d81554a`; source sesudah cleanup `fc9d1a727797e2f61cda46b1c87da694a52f3da36d7b502db38e46b47074e407`. Snapshot source, input dan output per dokumen tetap privat; metrik publik tidak memuat nilainya.

[Matriks cakupan](../coverage/jurisdiction-matrix.md) kini terikat pada source dan hasil cleanup. Petunjuk reproduksi ada pada [panduan coverage](../coverage/README.md).

## Pemeliharaan

Dari root proyek, jalankan `npm run format` untuk merapikan source dan `npm run format:check` untuk memeriksa format. CI memeriksa seluruh Python dan source frontend; TypeScript mengaktifkan `noUnusedLocals` serta `noUnusedParameters`.
