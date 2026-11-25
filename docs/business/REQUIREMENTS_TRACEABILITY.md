# Requirements traceability

Status implementasi dan eksekusi terakhir harus dibaca bersama [TEST_RESULTS](../qa/TEST_RESULTS.md). Path di bawah menghubungkan requirement ke modul; adanya modul tidak sama dengan lulus uji acceptance.

| PRD | Business/story | Implementasi | Verifikasi/gate |
|---|---|---|---|
| M01–M02 | B01, US01–02 | frontend/components, frontend/app/page.tsx | Browser upload/camera/mobile; izin kamera perlu perangkat |
| M03 | B04, US01 | backend/app/preprocessing/images.py | backend/tests input/quality/security |
| M04 | B01, US03 | backend/app/ocr/engine.py | Adapter tests + inference nyata terpisah |
| M05–M07 | B02, US03/08 | backend/app/extraction/spatial.py, backend/app/classification/jurisdictions.py, backend/app/profiles/loader.py | Parser/state/date regression tests; sampel layout nyata masih gap |
| M08–M10 | B02, US04 | backend/app/validation/rules.py, backend/app/schemas/models.py | Validasi/review tests dan UI field states |
| M11 | B02, US05 | frontend review + backend review API | Provenance dan revalidasi corrections |
| M12–M13 | B03, US06 | frontend components/types | Overlay alignment, copy/download/reset |
| M14 | B03, US07 | backend/app/main.py, frontend/app/api | API integration/contract/build |
| M15 | B04, US03 | frontend proxy/status + backend/core/errors.py | Unavailable/timeout/cancel/retry |
| M16 | B04, US10 | backend/app/core, backend/app/preprocessing, backend/app/security + frontend/lib/backend.ts | Auth, size/decode/rate/error; production review terpisah |
| M17 | B01–B05 | backend/tests, frontend tests, evaluation/tests, CI | Lihat laporan commands aktual |
| M18 | B05, US08–09 | evaluation/, docs/ai/JURISDICTION_COVERAGE.md | Metrics regression, authorized-real benchmark belum ada |
| S01–S02 | B06, US11 | Profile extension points dan roadmap | Belum ada profil desain state tervalidasi |
| C01 | B07, US12 | Roadmap | Belum implementasi; bukan syarat demo OCR |
| X01 | B08, BR10/13 | Scope document + UI limitations | Tidak menyatakan verifikasi identitas/keaslian |

Perubahan requirement harus memperbarui story, kontrak, test dan bukti coverage bersama. Review target proposed yang belum tercapai tidak boleh diubah menjadi angka achieved tanpa artefak evaluasi.
