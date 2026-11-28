# Accuracy follow-up — 28 November 2026

**Perbaikan terukur ditemukan pada kasus sintetis development, bukan pada foto identitas nyata.** Enam gambar yang sebelumnya gagal naik dari 23/30 menjadi 29/30 field tercetak benar. Seluruh field kritis benar bersamaan naik dari 0/6 menjadi 5/6. Uji layout skematis baru yang disisihkan justru menemukan dua dokumen gagal. Target 99% otomatisasi belum tercapai; seluruh hasil masih membutuhkan review.

Pengguna mengonfirmasi belum memiliki foto kamera/scan SIM berizin. Kedua benchmark tersebut tetap **belum dijalankan / `not_run`**, dengan akurasi null. Pekerjaan tidak berhenti pada kebutuhan data: manifest, validator, runner actual/reference/crop, error records, perbaikan kode, protokol transfer, sumber specimen, dan persiapan training telah dibuat dan diuji.

## Bukti 120/120 yang diaudit ulang

[Audit metode](FOLLOWUP_DIAGNOSTIC_METHOD.md) memeriksa jalur kode, referensi, mock, dan metadata. Hasil sebelumnya memang berasal dari `PaddleEngine → RecognitionService` pada gambar, bukan teks fixture yang disuntikkan ke OCR. Nama file, jawaban acuan, state/layout metadata tidak dikirim ke service; expected values dipakai setelah inference. Tidak ada import daftar nama fixture di aplikasi.

Unit yang benar adalah **24 gambar,6 kartu/identitas sintetis,6 layout skematis,4 augmentasi per kartu,120 anotasi field tercetak**. Angka120 terdiri dari license 24, DOB 24, expiry 24, first 8, given 12, family 20, full 4, suffix 4. Issuer/type diperiksa terpisah. Ini bukan120 dokumen,24 identitas, atau6desain resmi. Empat full-name-only cases tidak membuktikan first/given dan family secara independen.

Keterbatasan utamanya tetap gaya/typography yang sederhana dan sudah dipakai development. [Rerun akhir](followup/regression-current.json) mempertahankan **120/120**,48/48 field nama/suffix dan24/24 issuer. [Strict metrics](followup/regression-strict.json) tetap20/24 critical extraction yang dapat dibuktikan dan **0/24 automatic accuracy**. Tidak ada field kosong beranotasi tercetak, timeout atau processing error pada suite ini; semua 24memerlukan review. Hasil null/field tidak tercetak tidak menjadi kredit120 field.

## Data dan protokol yang sekarang tersedia

[Inventory](../data/dataset-inventory.json) akhir berisi **41 gambar,22 kelompok kartu sumber**:

| Sumber | Gambar / kelompok | Status bukti |
|---|---:|---|
| Kamera identitas nyata | 0/0 | Belum dijalankan |
| Scan identitas nyata | 0/0 | Belum dijalankan |
| Specimen resmi | 2/1 | Satu desain California; eksplorasi tanpa skor, anotasi belum diperiksa manusia |
| Sintetis authored | 39/21 | 24regresi +6development baru +9transfer |

Dua gambar specimen merupakan raster lengkap dari PDF dan crop dari kartu yang sama, bukan dua identitas. Satu desain resmi tersedia tidak berarti profil tervalidasi; **verified official profiles tetap 0**. Status seluruh50 states+DC dan kebutuhan pengumpulan ada di [dataset readiness](../data/DATASET_READINESS.md). Screenshot aplikasi dan OCR-token fixtures tidak dihitung sebagai foto sumber nyata.

Implementasi data:

- [Schema](../../evaluation/dataset.schema.json), [validator](../../evaluation/dataset.py), [inventory generator](../../evaluation/dataset_inventory.py), [template koleksi](../../evaluation/datasets/capture.template.dataset.json), dan [registry nyata kosong](../../evaluation/datasets/real_pending.dataset.json).
- Izin evaluasi/training/redistribusi terpisah; permission pending tidak dapat menjadi benchmark. Human review memerlukan reviewer dan tanggal aktual. Authored/machine-transcribed tidak dilabeli human verified.
- Per-field visibility membedakan readable/unreadable/not_printed; identifier tetap string. Hash file, card group, split, source kind dan kondisi dicatat. Foto ulang/augmentasi satu kartu tidak boleh melintasi split atau dipalsukan sebagai identitas independen melalui hash yang sama.
- Protokol A: kartu/identitas baru pada layout yang pernah dipakai. Protokol B: layout test tidak terdapat pada development/validation dan tidak dipakai tuning. Reference manifests dapat diperiksa bersama untuk leakage.
- Pilot pengumpulan:160 kelompok pada8 layout dikenal +80 kelompok pada4 layout yang disisihkan, masing-masing4 capture,40 negative inputs, serta kuota nama/label kecil/leading-zero yang dijabarkan dalam rencana. Rencana release terpisah memerlukan setidaknya400 kelompok test independen pada populasi yang didefinisikan; ini bukan jaminan99% atau bukti per-state.

Pencarian sumber menemukan MIDV-500/2020 dan DLC bukan subset US-DL yang cocok untuk klaim ini. Source/license dan kendala unduhan dicatat, bukan diasumsikan dari lisensi kode downloader. Satu [press-release DMV dari situs pemerintah](https://oag.ca.gov/system/files/media/dmv-press-release-dated-10012025.pdf) diperiksa byte/hash/pikselnya; [kebijakan penggunaan DMV](https://www.dmv.ca.gov/portal/conditions-of-use/) dicatat dengan pengecualiannya. [Fetcher yang dipin hash](../../evaluation/fetch_specimen.py) menyimpan asset secara private, untuk evaluasi lokal saja. Tidak ada foto identitas asli dari situs acak atau provider inference baru yang ditambahkan.

## Akar masalah dan perubahan produksi

1. **Alias di dalam nama:** `O'HAIR`, `HEIGHT-SMITH`, `DU-HAIR`, `CLASS-MOREAU`, `CLASS-JEAN` dapat dipotong atau menjadi hair/height/class. Boundary ASCII juga menganggap huruf beraksen sebagai pemisah, dan fuzzy alias dapat menghapus aksen sebelum mencocokkan label.
2. **Tipografi:** nilai nama di kanan label kecil bisa berada di luar jarak yang dihitung hanya dari tinggi label, walaupun satu baris/kolomnya jelas.
3. **Kompatibilitas:** pengecualian compound harus tetap membaca syntax field yang benar seperti `FN-AMINA`, numeric date delimiter, `SEX-F DOB:…`, dan `DL-AB123456`.

[labels.py](../../backend/app/extraction/labels.py) sekarang menggunakan batas kata Unicode dan pemeriksaan apostrof/hyphen/combining mark, tanpa mengubah karakter nama. Fuzzy matching tidak menghapus huruf/aksen nama untuk membuat alias Inggris. Identifier exception memakai bentuk identifier dan digit yang benar-benar teramati, bukan daftar nomor. [spatial.py](../../backend/app/extraction/spatial.py) menormalkan gap nama kanan dengan tinggi nilai yang dibatasi2×label, sambil menjaga pembatas field/kolom dan distant-text guard.

Tidak ada nama fixture, nama state tertentu, atau koordinat desain resmi yang ditambahkan ke extractor. Kontrak given names/full name/middle name, source evidence, leading zeros dan kebijakan review tetap dipertahankan. Pipeline revision kini `2026-11-28-compound-name-boundaries-1`.

## Perbandingan berpasangan dan diagnosis

Baseline source diambil dari working tree awal sebelum perubahan baru, termasuk perbaikan audit sebelumnya. Snapshot tersimpan di `artifacts/private/followup-baseline/backend`; [hash baseline/final](followup/source-freeze.json) dan hash gambar memastikan perbandingan yang sama. Snapshot baseline sesuai hash dari run 120/120sebelumnya. Baseline/current menggunakan subprocess terpisah, model/config yang sama dan input yang sama.

Enam kartu development dibuat untuk mereproduksi alias/typography defect, dengan tiga layout skematis. Jadi kenaikan berikut merupakan bukti regresi terarah, bukan estimasi populasi atau foto nyata. [Hasil actual OCR berpasangan](followup/paired-development.json):

| Metrik | Baseline | Sesudah | Cakupan |
|---|---:|---:|---|
| First name | 1/2 | 2/2 | 2 kartu dengan label first |
| Whole given names | 3/4 | 3/4 | 4 kartu dengan label given |
| Family name | 1/6 | 6/6 | 6 kartu |
| License number / DOB / expiry / issuer | masing-masing 6/6 | masing-masing 6/6 | 6 kartu |
| Printed field exact | 23/30 | 29/30 | 30 field pada6 gambar/kartu |
| Critical-document exact | 0/6 | 5/6 | Lima slot kritis benar bersamaan |
| Automatic acceptance coverage / automatic accuracy | 0/6;0/6 | 0/6;0/6 | Seluruh input |
| Review / recapture | 6/6;5/6 | 6/6;0/6 | Seluruh input |
| Field kosong tercetak / partial document | 5/30;5/6 | 0/30;0/6 | Empty berbeda dari nilai salah |
| Timeout / processing failure | 0/6;0/6 | 0/6;0/6 | Seluruh input |
| Warm backend p50 / p95, n=5 | 8497/8602ms | 2131/7398ms | Cold dipisahkan dalam JSON |

Acceptance precision dan high-confidence automatic-error rate bernilai **null**, karena tidak ada hasil diterima otomatis. Interval per field/critical ada pada JSON; dengan 6 identitas bukti sangat kecil (critical5/6 bootstrap CI `[0.5,1.0]`). Confidence OCR tidak menjadi akurasi atau dasar acceptance.

Jalur reference text+geometry memakai extractor/validation yang sama tetapi sengaja melewati detector/recognizer. Hasil **0/6→6/6** mengisolasi bug mapping. Reference berstatus **authored**, bukan pemeriksaan manusia. Jalur manual-crop actual OCR **0/6→5/6** dilaporkan terpisah dan tidak menambah keberhasilan full-image OCR.

Satu kasus tetap salah: `LÉA INÈS` terbaca `LEA INES`. Model alternatif sebagai primary menghasilkan `LÉA INÉS`, yang juga tidak exact. Tidak ada restorasi aksen dari daftar nama atau substitusi agar lolos skor. [Candidate v5-primary](followup/model-v5-primary-development.json) tetap29/30 dan5/6critical; warm p95≈2143ms pada5 request, tetapi tidak meningkatkan exact extraction pada data ini. Primary produksi tetap v4; tidak ada promosi model berdasarkan enam contoh ini.

Catatan ablation: parser-only setelah perbaikan lexical sudah 5/6, lalu perbaikan typography menutup kasus ke6. Angka intermediate itu adalah pengamatan diagnosis; tidak tersedia snapshot intermediate lengkap untuk mengklaim benchmark OCR before/after terpisah. Dua current runs intermediate diarsipkan private dan dikeluarkan: satu mendeteksi source berubah saat berjalan, satu stabil tetapi mendahului fix kompatibilitas final. Source final identik selama paired final, regresi dan transfer yang dipublikasikan.

## Test yang disisihkan: kegagalan tetap dilaporkan

Sembilan probe sintetis transfer telah dibuat sebelum konfigurasi final, disembunyikan dari agent yang memperbaiki extractor, dan tidak dipakai tuning. Mereka bukan holdout foto nyata, desain resmi, atau anotasi manusia independen. [Generator](../../backend/scripts/create_transfer_fixtures.py) dan [adapter protokol](../../evaluation/adapt_transfer.py) membuat pengujian dapat diulang.

| Protokol | Gambar/kartu | Printed fields | Critical exact | Automatic accuracy |
|---|---:|---:|---:|---:|
| [A: kartu baru, 6 layout dikenal](followup/transfer-known-layout.json) | 6/6 | 30/30 | 5/6 | 0/6 |
| [B: 3 layout skematis baru](followup/transfer-unseen-layout.json) | 3/3 | **10/16** | **1/3** | 0/3 |

Pada A, full-name-only case tidak memiliki anotasi komponen given/family yang independen; tetap masuk denominator sebagai incomplete annotation, bukan dianggap otomatis benar. Pada B, nama beraksen gagal exact; layout dengan jarak label–nilai sangat lebar memiliki teks OCR yang benar tetapi lima field tidak dipetakan. Konfigurasi tidak diubah setelah melihat hasil B. Failure log menjadi input development iterasi berikutnya yang membutuhkan test baru, bukan alasan menaikkan skor holdout ini.

[Error index](followup/error-index.json) mengarah ke per-sample private records: field, expected/actual, raw OCR terkait, bbox/crop, first-stage hypothesis, layout dan waktu. Klaim tahap yang belum dapat dipisahkan tetap berupa hipotesis; tidak ada akurasi detector yang direka dari OCR score.

## Specimen resmi dan batas waktu yang nyata

[Eksplorasi specimen](followup/specimen-exploratory.json) merupakan run eksplorasi lebih awal pada hash `3577690a…`, sebelum perubahan kompatibilitas delimiter final; ini bukan run source final `a35737…`. Eksperimen tersebut menjalankan OCR sungguhan pada dua gambar dari satu kartu resmi, dengan **accuracy=null**, karena anotasi masih machine-transcribed. Raster lengkap dari PDF memerlukan **14,26 detik**, dengan **14,09 detik pada primary OCR tunggal**; tanpa field yang terisi. Crop manual memerlukan8,41 detik dan mengisi6 candidate fields, tetapi nama/DOB/expiry masih terlewat. Ini bukan keberhasilan critical-document dan bukan bukti perbaikan foto asli.

Raw crop OCR sudah memuat `SAMPLE`/`JANICE`, tetapi referensi kecil1/2 tidak terbaca dan beberapa label tanggal menyatu/rusak. Tidak ada aturan yang menebak given/family dari urutan dua kata tanpa bukti. Kasus ini memerlukan pemeriksaan manusia atas reference/box untuk memisahkan deteksi label kecil, recognition, dan asosiasi field.

Analisis CV tanpa OCR menemukan0 proposal existing pada page. Kartu hanya4,105%page dan tepinya tidak membentuk contour tertutup; menurunkan threshold area atau Canny saja tidak membantu. Prototype warna bisa mendekati crop tetapi parameter tetangga memilih headline/merger artikel. Prototype tidak dipromosikan sebagai crop otomatis dari satu contoh. Private script/report `artifacts/private/official-specimens/probe_cv_geometry.py` merekam eksperimen ini tanpa mengubah piksel identitas.

**Deadline respons API 10 detik tidak sama dengan hard termination komputasi.** Thread native yang sudah berjalan dapat melewati10 detik; API timeout mempertahankan slot sampai benar-benar selesai. Specimen full-page membuktikan batas ini secara konkret. Retry/pembatalan tidak menambah antrean kerja berat tanpa batas, tetapi hard-kill10 detik tetap memerlukan worker process terisolasi yang dapat dihentikan/restart. Tidak ada klaim bahwa target ini sudah selesai.

## Browser, isolasi dan verifikasi

[Browser actual OCR](followup/browser-development.json) memakai6authored dev cards,1cold+6warm requests, tanpa route mock. Ketujuh respons, mapping API→form→compactJSON, crop dan signed correction/provenance berjalan; **0 propagation error**. Satu dari7 request gagal terhadap nilai acuan karena aksen yang juga salah di API, bukan UI kehilangan data. Exit1 harness sengaja mempertahankan failure tersebut.

Cold klik→render2747ms. Warm n=6: p50≈2000ms (dibulatkan ke 1 ms),p95≈7037ms,max8666ms. Median tepat di batas target memerlukan replikasi; p95≤5 detik belum tercapai. Tidak ada baseline browser untuk enam gambar ini, sehingga percepatan browser before/after tidak dibuat. Kamera fisik tidak diuji. Tidak ada database/persistence baru; koreksi tetap stateless/session seperti kontrak aplikasi.

[Concurrency API nyata](followup/service-concurrency.json) pada kapasitas1worker memproses satu kartu dan mengembalikan429 `OCR_BUSY` untuk request bersamaan; dua recovery requests berikutnya benar untuk masing-masing identitas. Tidak ada pertukaran data. Ini bukan load benchmark produksi banyak worker.

Verifikasi kode akhir: **502 pytest checks +13subtests lulus**, Ruff lulus; **26 Playwright contract/failure tests lulus**. Failure tests menggunakan mock secara terpisah dari actual OCR. Tidak ada source frontend produk yang diubah pada follow-up; CLI browser diperluas untuk membedakan kesalahan OCR terhadap reference dari kesalahan propagasi API/UI.

## Training dan langkah berikutnya

[Training readiness](../ai/TRAINING_READINESS.md), [recipes](../../evaluation/training-recipes.json), dan [exporter](../../evaluation/training_export.py) menyiapkan format detector/recognizer, perintah train/eval yang dipin versi, permission gates, EXIF/geometry, private outputs dan pengecualian test identities. Hasil [readiness](followup/training-readiness.json) adalah `not_ready`; training tidak dijalankan. Tidak ada data real berizin/human-reviewed atau checkpoint training yang siap.

Keputusan: bug lexical/typography ditangani dengan kode biasa. Label kecil yang tidak terdeteksi, full-page locator dan aksen memerlukan diagnosis/label crop nyata sebelum memilih detector/recognizer/layout training. Dictionary v4yang tersedia berisi 95 karakter tanpa É/È; v5 berisi 436 dengan keduanya, tetapi masih salah pada aksen tertentu. Menambah fine-tuning tanpa dictionary dan ground truth yang sesuai tidak membuktikan peningkatan.

Yang belum dapat diverifikasi: peningkatan akurasi pada foto kamera/scan nyata; known/unseen official-layout generalization; threshold/calibration acceptance; target99%; kamera fisik dan jaringan produksi; native hard termination 10 detik. Data/izin/reviewer yang dibutuhkan, jumlah, layout dan kondisi foto sudah dijabarkan secara konkret dalam rencana pengumpulan.

## Perintah pengulangan

Jalankan inference secara serial, tanpa training/build berat bersamaan:

```sh
.venv/bin/pytest -q backend/tests evaluation/tests
.venv/bin/ruff check backend evaluation
.venv/bin/python backend/scripts/create_compound_name_fixtures.py --output artifacts/private/compound-name-development
.venv/bin/python -m evaluation.diagnose artifacts/private/compound-name-development/manifest.json \
  --baseline-app-root artifacts/private/followup-baseline/backend --app-root backend \
  --output-dir artifacts/private/replay-paired --report /private/tmp/replay-paired.json
.venv/bin/python backend/scripts/check_robustness.py --reuse-fixtures --report /private/tmp/regression24.json
.venv/bin/python -m evaluation.dataset evaluation/datasets/robustness.dataset.json
.venv/bin/python -m evaluation.diagnose evaluation/datasets/real_pending.dataset.json \
  --output-dir artifacts/private/real-pending --report /private/tmp/real-pending.json
.venv/bin/python -m evaluation.training_export evaluation/datasets/real_pending.dataset.json --inspect
```

Transfer sudah dievaluasi sekali; jangan menyesuaikan produksi terhadap output ini lalu menyebut rerun sebagai holdout baru. Untuk replay tetap, buat fixture dengan generator, bind ke source fingerprint memakai `evaluation.adapt_transfer`, lalu jalankan masing-masing registry A/B dengan `evaluation.diagnose`. CLI browser dari `frontend/` mendukung `--dataset ../artifacts/private/compound-name-development/manifest.json --runs 1 --cold-start-confirmed`; cold flag hanya benar setelah restart service baru yang belum inference.

Seluruh model tetap lokal pada hardware yang sama dengan audit sebelumnya: macOS arm64, 18 logicalCPU, 48 GiB,PaddleOCR3.7.0/Paddle3.0.0; detector v5 mobile, primary English v4 mobile, alternate English v5 mobile. Tidak ada cache respons; tiap gambar di-decode dan diproses ulang. Versi/library/config, phase, stage timing, resource dan input/source fingerprints tersedia pada JSON actual. Source berubah dari hash 65b25d… menjadi a35737…, dan perubahan masih lokal, belum di-push/deploy.
