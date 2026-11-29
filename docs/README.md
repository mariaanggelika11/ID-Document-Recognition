# Dokumentasi Clearline

Untuk menjalankan aplikasi, mulai dari [README proyek](../README.md) atau [setup lokal](operations/LOCAL_SETUP.md). Dokumen di bawah membedakan kondisi implementasi terbaru dari laporan percobaan sebelumnya.

## Rujukan utama

| Kebutuhan | Dokumen |
| --- | --- |
| Cleanup source dan pemeriksaan regresi | [Cleanup, 29 November 2026](qa/CODE_CLEANUP_2026_11_29.md) |
| Kecepatan OCR, bandwidth dan regresi terbaru | [Audit latensi, 29 November 2026](ocr/LATENCY_AUDIT_2026_11_29.md) |
| Fallback OCR Maryland per baris | [Fallback Maryland, 29 November 2026](ocr/MARYLAND_ROW_FALLBACK_2026_11_29.md) |
| Cakupan 50 state dan D.C. | [Matriks yurisdiksi](coverage/jurisdiction-matrix.md) |
| Kesiapan data dan anotasi | [Dataset readiness](data/DATASET_READINESS.md), [training readiness](ai/TRAINING_READINESS.md) |
| Kontrak API, field dan review | [Backend contract](../backend/CONTRACT.md) |
| Menjalankan benchmark | [Panduan evaluasi](../evaluation/README.md), [full-document contract](../evaluation/FULL_DOCUMENT_CONTRACT.md) |
| Setup dan masalah lokal | [Setup](operations/LOCAL_SETUP.md), [troubleshooting](operations/TROUBLESHOOTING.md) |
| Build APK dan menjalankan Android | [Panduan Android](operations/ANDROID_APP.md), [README mobile](../mobile/README.md) |
| Deployment | [Deployment guide](operations/DEPLOYMENT_GUIDE.md), [release checklist](operations/RELEASE_CHECKLIST.md) |

Angka pada laporan terbaru berasal dari regression sintetis dan diagnosis contoh pengguna. Foto kamera/scan nyata berizin dengan anotasi manusia belum tersedia; seluruh desain SIM AS belum tervalidasi. Laporan bertanggal menyimpan hasil pada revisi source masing-masing.

## Kelompok dokumen

| Folder | Isi |
| --- | --- |
| [architecture/](architecture/) | Arsitektur, aliran data, API dan keputusan teknologi |
| [business/](business/) | Scope, kebutuhan, aturan, roadmap dan risiko |
| [ai/](ai/) | Model, strategi OCR, dataset dan batasan |
| [data/](data/) | Inventory dan manifest tersanitasi |
| [coverage/](coverage/) | Matriks dan gap pengujian per yurisdiksi |
| [operations/](operations/) | Setup, deployment dan pemeliharaan |
| [security/](security/) | Privasi, retensi dan keamanan |
| [qa/](qa/) | Rencana, kasus dan hasil pengujian |
| [ui-ux/](ui-ux/) | Spesifikasi UI dan screenshot bukti pengujian |

## Riwayat dan bukti pengujian

Laporan berikut tetap disimpan untuk menelusuri perubahan. Gunakan revisi source, cohort dan denominator pada setiap laporan ketika membandingkan hasil.

- [Audit 51 yurisdiksi](ocr/JURISDICTION_AUDIT_2026_11_28.md)
- [Audit end-to-end](ocr/END_TO_END_AUDIT_2026_11_28.md) dan [performance/deadline](ocr/PERFORMANCE_DEADLINE_AUDIT.md)
- [Follow-up akurasi](ocr/ACCURACY_FOLLOWUP_2026_11_28.md) dan [metode diagnosis](ocr/FOLLOWUP_DIAGNOSTIC_METHOD.md)
- [Alamat lengkap](ocr/ADDRESS_COMPLETENESS.md) dan [pemetaan komponen nama](ocr/NAME_COMPONENT_MAPPING_REVISION.md)
- [Robustness umum](ocr/GENERAL_ROBUSTNESS_REPORT.md), [kualitas gambar](ocr/URGENT_QUALITY_REPORT.md) dan [capture kamera](ocr/CAMERA_CAPTURE_REVISION.md)
- [Revisi OCR awal](ocr/OCR_REVISION_REPORT.md), [analisis akar masalah](ocr/OCR_ROOT_CAUSE_ANALYSIS.md) dan [laporan engineering](ENGINEERING_REPORT.md)

File JSON di [ocr/followup/](ocr/followup/) dan [ocr/before-after/](ocr/before-after/) merupakan bukti metrik tiap eksperimen. Screenshot dan laporan lama bukan asset yang dimuat aplikasi. Input, prediksi per dokumen dan snapshot source yang bersifat private dikecualikan dari Git; lihat petunjuk reproduksi pada laporan terkait.
