# Audit US Driver License — 28 November 2026

Belum ada bukti foto nyata berizin untuk satu pun dari 51 yurisdiksi. Seluruh 51 kode terdaftar dan memakai pipeline generik; tidak ada profil desain resmi atau yurisdiksi yang tervalidasi. Perbaikan dapat dibuktikan pada data sintetis pengembangan, bukan seluruh kartu yang beredar.

## Hasil utama dan cakupan

Cohort perbandingan utama berisi **45 gambar / 27 kartu fiktif / 13 layout skematis**, dari CA, CO, FL, MI, NV, NY, TX, VA, WA dan DC. Gambar serta anotasi identik pada baseline dan hasil final. Enam dokumen membaik dan tidak ada dokumen yang sebelumnya benar menjadi salah. Evaluasi ini merupakan regression development: transfer probes lama telah terekspos, sehingga tidak diperlakukan sebagai holdout independen.

| Metrik cohort utama | Baseline | Final |
| --- | --- | --- |
| Field tercetak, canonical exact | 336/377 (89.12%) | 356/377 (94.43%) |
| Field tercetak, normalized exact | 336/377 (89.12%) | 356/377 (94.43%) |
| Raw transcription exact | 336/377 (89.12%) | 356/377 (94.43%) |
| Dokumen lengkap, termasuk alamat | 27/45 (60.00%) | 33/45 (73.33%) |
| Auto-accept | 0/45 (0%) | 0/45 (0%) |
| Review | 45/45 (100%) | 45/45 (100%) |
| Recapture pada cohort terbaca | 0/45 | 0/45 |
| Error / timeout pada cohort ini | 0/45 | 0/45 |
| Nilai salah tetap dikeluarkan | 7 | 3 |
| Field terbaca yang hilang | 34 | 18 |
| Emisi pada slot berlabel not_printed | 6 | 6 |
| Dokumen salah diterima otomatis | 0; tidak ada yang accepted | 0; tidak ada yang accepted |
| Backend p50 / p95 | 2.229s / 7.238s | 2.161s / 5.782s |
| Total pemanggilan model | 61 | 57 |
| Total panggilan setelah pembacaan pertama | 16 | 12 |

Auto-accept precision **tidak terdefinisi**, bukan 100%, karena denominator accepted nol. Konfigurasi sekarang tetap meminta review: belum ada validation set dan kebijakan acceptance terkalibrasi. Ini belum merupakan keberhasilan otomatis untuk penggunaan produksi.

Dari 45 input, 40 mempunyai anotasi semantik lengkap. Lima kasus full-name-only tidak mempunyai bukti terpisah untuk given/family name; kelimanya tetap masuk denominator dokumen dan tidak mendapat kredit sukses. Nama tidak dipecah berdasarkan kata terakhir. Raw document exact masih unscorable pada 45 kasus karena API klasifikasi issuer tidak menyediakan raw_value; exact kode issuer dinilai secara terpisah. Raw field yang kosong pada sumber terbaca dihitung gagal, tidak dikeluarkan untuk menaikkan skor.

Tiga kartu sintetis tambahan menguji field produk yang belum tercetak pada cohort utama: **58/58 field dan 3/3 dokumen benar pada baseline maupun final**. Cohort tambahan ini terpisah; hasilnya tidak dianggap perbaikan pada 45 gambar utama. Ketiganya hanya satu layout skematis, bukan bukti desain Colorado resmi.

Inventory terdaftar berisi **52 gambar / 32 kelompok kartu**: 50 gambar sintetis dari 31 kelompok fiktif dan dua derivatif specimen resmi California dari satu kartu fiktif. Sebanyak 48 gambar sintetis dari 30 kelompok mempunyai anotasi authored dan diuji pada source final. Dua gambar Maryland lama masih draft karena provenance authoring/review tidak lengkap. Dua specimen California berstatus machine_transcribed, belum human_verified, sehingga pembacaan aktualnya tidak dinilai sebagai akurasi. Foto kamera nyata dan scan nyata: **0**.

Matriks lengkap [51 yurisdiksi](../coverage/jurisdiction-matrix.md) memisahkan registered, generic implemented, current tested dan validated, beserta source-kind, cohort, desain/versi, orientasi dan kondisi. [CSV](../coverage/jurisdiction-matrix.csv), [detail cells](../coverage/jurisdiction-cells.csv), [kekurangan bukti per state](../coverage/jurisdiction-gaps.csv), dan [manifest inventory tanpa nilai identitas](../data/jurisdiction-dataset-manifest.json) tersedia. WA adalah Washington state; DC adalah District of Columbia. Jumlah state berlabel pada gambar sintetis bukan jumlah state yang diuji dengan foto nyata.

## Semua field produk

Denominator hanya mencakup field yang secara eksplisit readable pada referensi. Not_printed, unreadable, cropped dan out_of_scope dipisahkan; null tidak mendapat kredit akurasi. Normalisasi mempertahankan aksen, tanda hubung, apostrof, leading zero dan ZIP+4. Normalisasi tanggal hanya MM/DD/YYYY yang tidak ambigu menjadi ISO; Unicode NFC dan whitespace folding tidak mengarang karakter.

| Field | Baseline utama | Final utama | Supplement 3, final |
| --- | --- | --- | --- |
| address_line_2 | 0/4 (0.00%) | 4/4 (100.00%) | not_run / unscorable |
| city | 28/37 (75.68%) | 31/37 (83.78%) | 3/3 (100.00%) |
| date_of_birth | 44/45 (97.78%) | 45/45 (100.00%) | 3/3 (100.00%) |
| document_discriminator | not_run / unscorable | not_run / unscorable | 3/3 (100.00%) |
| endorsements | not_run / unscorable | not_run / unscorable | 3/3 (100.00%) |
| expiration_date | 44/45 (97.78%) | 45/45 (100.00%) | 3/3 (100.00%) |
| eye_color | not_run / unscorable | not_run / unscorable | 3/3 (100.00%) |
| first_name | 13/13 (100.00%) | 13/13 (100.00%) | 3/3 (100.00%) |
| full_name | 5/5 (100.00%) | 5/5 (100.00%) | not_run / unscorable |
| given_names | 24/27 (88.89%) | 25/27 (92.59%) | not_run / unscorable |
| hair_color | not_run / unscorable | not_run / unscorable | 3/3 (100.00%) |
| height | not_run / unscorable | not_run / unscorable | 3/3 (100.00%) |
| issue_date | not_run / unscorable | not_run / unscorable | 3/3 (100.00%) |
| issuing_jurisdiction | 45/45 (100.00%) | 45/45 (100.00%) | 3/3 (100.00%) |
| last_name | 39/40 (97.50%) | 40/40 (100.00%) | 3/3 (100.00%) |
| license_class | not_run / unscorable | not_run / unscorable | 3/3 (100.00%) |
| license_number | 44/45 (97.78%) | 45/45 (100.00%) | 3/3 (100.00%) |
| middle_name | not_run / unscorable | not_run / unscorable | 1/1 (100.00%) |
| name_suffix | 6/6 (100.00%) | 6/6 (100.00%) | not_run / unscorable |
| real_id_indicator | not_run / unscorable | not_run / unscorable | not_run / unscorable |
| restrictions | not_run / unscorable | not_run / unscorable | 3/3 (100.00%) |
| sex | not_run / unscorable | not_run / unscorable | 3/3 (100.00%) |
| state | 28/36 (77.78%) | 30/36 (83.33%) | 3/3 (100.00%) |
| street_address | 33/37 (89.19%) | 36/37 (97.30%) | 3/3 (100.00%) |
| under_21_indicator | not_run / unscorable | not_run / unscorable | not_run / unscorable |
| weight | not_run / unscorable | not_run / unscorable | 3/3 (100.00%) |
| zip_code | 28/37 (75.68%) | 31/37 (83.78%) | 3/3 (100.00%) |

Nilai 100% dari 1–48 pengamatan bukan validasi target 99% populasi. Interval bootstrap berkelompok menurut kartu disimpan pada laporan JSON; variasi dari kartu yang sama tidak dianggap kartu independen. Indikator REAL ID/under-21 belum memiliki detektor visual tervalidasi dan tidak dipromosikan menjadi fitur teruji hanya karena slot ada pada schema.

## Perubahan dan akar penyebab

1. **Alamat beberapa baris:** parser baru menyambung kelanjutan jalan dengan batas geometri dan akhiran jalan yang bertipe; memisahkan APT/UNIT/SUITE; mempertahankan PO Box, leading zero dan ZIP+4. Nilai city/ZIP dapat dipulihkan tanpa menebak address state dari issuer. Label tetangga, kolom lain dan tulisan donor tidak boleh masuk ke alamat. Enam renderer-oracle address cases tetap terpisah dari OCR gambar; seluruh mapping oracle benar, tetapi OCR gambar masih dapat salah membaca tanda baca.
2. **Nama pada baris berjauhan:** kasus DC lama mempunyai lima nilai yang benar pada output OCR, tetapi jarak label ke nilai melebihi batas lama. Fallback generik sekarang mensyaratkan judul SIM dan issuer terdeteksi secara independen, label kuat yang cocok tepat, satu kelompok nilai bertipe per baris, pola kolom berulang pada beberapa field, serta tidak ada label saingan. Kandidat lama yang valid tetap diprioritaskan. Tidak ada koordinat/state-specific template. Lima field pada gambar DC kini benar dengan satu panggilan model.
3. **Tanggal dengan referensi menempel:** 3DOB/4aISS/4bEXP hanya dipisahkan ketika alias sesuai field, tanggal kalender valid dan konteks SIM independen tersedia. Penomoran tidak dipakai untuk menebak nama atau identifier.
4. **Native OCR yang melewati deadline:** API sekarang memakai worker process lokal persisten. Watchdog mencakup inference dan framing IPC send/recv; timeout/disconnect menghentikan proses, lalu pemilik request reap sebelum slot dapat dipakai kembali. Model tetap warm pada request normal. Thread mode kompatibilitas tetap dijelaskan sebagai tidak bisa membunuh native call. Command/result dokumen dilepas setelah response, model tetap cached; API key tidak dimasukkan ke child Settings (environment proses tetap diwariskan).
5. **Evaluasi:** full-document contract kini mencakup alamat dan semua field readable, dengan guard FRONT_ONLY, input/source hashes, exact pasangan baseline/current, state/type/condition/source partitions, error taxonomy, dan raw transcription terpisah dari canonical truth. Koreksi manusia, oracle dan manual crop tidak masuk angka OCR gambar otomatis. Unknown mapping tidak diganti menjadi not_printed agar terlihat benar.

Tiga nilai salah pada cohort final terdiri dari dua given-name dengan aksen dan satu street dengan perbedaan OCR/segmentasi; 18 field hilang adalah enam city/state/ZIP triplets. Enam emisi pada slot not_printed adalah locality raw yang dipertahankan sebagai address_line_2 dengan provenance unparsed_address_line dan status review; metrik tetap menandainya sebagai emisi semantik salah, walaupun teksnya berasal dari gambar. Tidak ada proven swap atau field tanpa grounding eksplisit pada metadata yang diperiksa; ini tidak membuktikan seluruh kemungkinan tebakan telah terukur. Ledger publik hanya berisi sample ID, field dan hipotesis tahap, tanpa nilai identitas.

## Pipeline, konfigurasi dan bukti

Upload multipart melewati batas ukuran dan MIME di Next proxy serta FastAPI; EXIF/crop/preprocessing menghasilkan gambar kerja dan transform koordinat; Paddle menghasilkan teks, skor mentah dan quadrilateral; klasifikasi issuer terpisah dari address state; ekstraksi label/spatial/row dan retry terbatas dilanjutkan normalisasi/validasi; API ditandatangani untuk review; UI menampilkan field terbaca dan JSON yang dipilih pengguna. Full response tetap internal untuk koreksi; prediksi awal/raw/evidence tidak ditimpa oleh nilai hasil koreksi. Tidak ada prompt LLM, provider OCR baru, response cache hasil identitas, barcode/PDF417, verifikasi DMV atau pemeriksaan keaslian.

Primary: PP-OCRv5_mobile_det + en_PP-OCRv4_mobile_rec; alternatif lokal en_PP-OCRv5_mobile_rec dengan policy adaptive. Maksimum tujuh panggilan OCR bersama (termasuk retry atribut), deadline total maksimum 10s, concurrency satu dan tanpa antrean pekerjaan baru ketika sibuk. Tidak ada training baru atau enhancement generatif. CPU Apple M5 Pro, 18 logical CPU, 48 GiB, macOS arm64; dependency, model-artifact hashes dan konfigurasi tercatat di [runtime inventory](followup/runtime-inventory.json).

Pipeline final `f2755e54804726a86cdcfad6dafa98d569ff9b420e808e2cf6bc191f59bdd6dc`; revision `2026-11-28-address-row-deadline-3`. Baseline source `36c7c2dffd1c634febc6ff7e39c6a542fc6f1523a830539ad39ce92791ce4b01` adalah snapshot working tree sebelum task ini, bukan HEAD bersih. Git HEAD tetap commit30832cc4596e27e10548bbf7efc746c3cb1df527 pada branch development; perubahan audit masih working tree. Manifest utama `bcff4598ccbb1184826601ffc2e958cbf3d0aafe541b230986836ab5a238212d`. Source dan gambar tidak berubah selama setiap run. Snapshot private hanya app/profiles, tanpa .env atau secret. Percobaan awal v1 dan kandidat44e050 dipertahankan sebagai historical/candidate; hanya source final di atas disebut current.

[Paired utama](followup/state-audit-final-paired.json), [paired supplement](followup/state-audit-final-attributes-paired.json), dan [hasil final aktual](followup/state-audit-final-main.json) menyimpan numerator, denominator, source/record hashes, stage timing dan interval. Diagnose memanggil RecognitionService langsung di proses evaluasi; pengukuran ini tidak membuktikan penghentian native job API. Batas API diuji terpisah di bawah.

Rujukan resmi: [California DMV release 1 Oktober 2025](https://oag.ca.gov/system/files/media/dmv-press-release-dated-10012025.pdf) mendokumentasikan satu desain contoh dan menyatakan kartu desain lama tetap berlaku sampai kedaluwarsa; tanggal issue bukan penentu desain universal. Referensi [AAMVA 2025](https://www.aamva.org/getmedia/81af105d-8b1b-45e1-aa46-f1800a259ed1/AAMVADLIDCardDesignStandard2025.pdf) dan [AAMVA Oktober 2026](https://aamva.org/getmedia/feab821e-baa5-4524-b865-3eb172b51acd/2026-DLID-Card-Design-Standard.pdf) diperiksa untuk label/ref tanggal dan semantik given names; tidak diasumsikan semua state atau semua kartu yang beredar telah mengadopsinya. Referensi diakses 28 November 2026; katalog sumber ada di evaluation/jurisdiction-reference-evidence.json.

## Mengulang evaluasi

```sh
.venv/bin/pytest -q backend/tests evaluation/tests
.venv/bin/ruff check backend/app backend/tests backend/scripts evaluation
.venv/bin/python -m evaluation.diagnose artifacts/private/state-audit/full-regression-v2.dataset.json --baseline-app-root artifacts/private/state-audit-baseline/backend --app-root backend --output-dir artifacts/private/state-audit-rerun --report docs/ocr/followup/state-audit-rerun.json
.venv/bin/python -m evaluation.compare_full_scope artifacts/private/state-audit/full-regression-v2.dataset.json --baseline-records artifacts/private/state-audit-rerun/baseline/records.json --current-records artifacts/private/state-audit-rerun/after/records.json --output docs/ocr/followup/state-audit-rerun-paired.json
.venv/bin/python -m evaluation.coverage_matrix --evidence artifacts/private/state-audit/coverage-evidence-final.json --output-dir docs/coverage --public-manifest docs/data/jurisdiction-dataset-manifest.json
```

Manifest/gambar berizin dan per-sample raw predictions disimpan private, bukan dijadikan data publik. Anotasi specimen/foto nyata memerlukan pemeriksaan manusia bertanggal; jawaban AI tidak dapat menjadi human_verified. [Kontrak full document](../../evaluation/FULL_DOCUMENT_CONTRACT.md), annotation guidelines, dataset schemas, collector template dan grouping/split guards tersedia dalam evaluation/. Pakai output directory baru untuk percobaan baru dan jangan menimpa referensi.

## API, browser dan batas performa

Pengujian browser aktual melewati Chrome → Next proxy → FastAPI → worker Paddle, tanpa route mocks. Ada **19 analisis**: satu contoh dari masing-masing 14 layout authored, dua Maryland draft, dua derivatif specimen resmi California, dan pengulangan input pertama. Hasil: **18 response200/result visible, satu504/error visible, nol JavaScript error**. Dari15 hasil dengan anotasi authored,14 cocok seluruh field dan satu gagal pada given names beraksen. Tiga hasil lainnya unscored; bukan tiga keberhasilan akurasi.

Nilai API → editor UI → JSON konsisten pada seluruh18 hasil yang tampil, termasuk field tambahan setelah pengguna mengaktifkan Include these details in JSON. Koreksi bertanda source=user, raw/original/evidence dan signature baru diperiksa melalui endpoint review aktual; koreksi tersebut tidak masuk metrik OCR. Ukuran/koordinat crop dan decoding gambar juga diperiksa. [Ringkasan browser tanpa nilai identitas](followup/state-audit-browser.json) mencatat field yang gagal serta tipe sumber. Kamera fisik belum diuji; tes capture menggunakan video fixture.

Latency Analyze-click → hasil/error pada probe browser final:

| Lingkup | p50 | p95 | Maksimum | Timeout |
| --- | --- | --- | --- | --- |
|18 hasil yang selesai|2.216s|3.715s|6.549s|Kasus timeout dihitung terpisah|
|Semua19 hasil/error|2.216s|6.879s|9.849s|1/19 (5,26%), halaman specimen penuh|

Cold start terkonfirmasi pada source final dalam percobaan sebelumnya: 3.446s sampai hasil, termasuk model load. Label warm di urutan request tidak membuktikan proses tetap hangat setelah timeout; model_phase dan worker_generation aktual disimpan per hasil. Tidak ada cache response dokumen. Semua pengujian dilakukan pada satu host/concurrency satu; ini bukan SLA Docker/produksi.

Target praktis p50≤2s dan p95≤5s **belum tercapai secara konsisten**: backend cohort45 masih p95≈5,78s, p50≈2,16s; input sulit dan timeout tetap ada. Perbaikan row association mengurangi total panggilan61→57 dan retry16→12, bukan menambah model baru. P95 cohort yang sama turun≈1,46s; ukuran sampel dan variasi host membatasi kesimpulan performa.

Probe native halaman specimen besar pada API lama memerlukan11,146s untuk mengembalikan504 dan dua readiness check setelahnya masih busy. Pada source final, error504 tampil dalam **9.881s**, diikuti ready200 dalam0.880s setelah model worker baru dimuat, **tanpa OCR_BUSY sesudah timeout**. Pembatalan klien saat request telah admitted menghentikan child dan pulih ready dalam1.009s. Watchdog juga diuji memakai proses OS aktual yang macet saat menulis2MB dan menerima pickle parsial. Batas10s adalah kebijakan aplikasi dengan reserve penghentian, bukan jaminan real-time OS atau keberhasilan pengenalan semua gambar. [Deadline](followup/worker-deadline-final.json), [cancel](followup/worker-client-cancel-final.json), [concurrency](followup/state-audit-concurrency.json).

Dua request paralel menghasilkan satu200 dan satu429 OCR_BUSY sesuai kapasitas satu worker; dua identitas berbeda kemudian berhasil diproses serial dengan request ID baru. Percobaan browser awal terkena limiter default30 request/menit, yang juga menghitung capabilities/review. Percobaan itu tetap disimpan; probe terkontrol memakai1000/menit agar menguji OCR, lalu layanan lokal dikembalikan ke default. Konfigurasi produksi tidak diubah menjadi1000.

[Probe kondisi input](followup/state-audit-api-input-scenarios.json) menghasilkan **11/12 kriteria lulus**: JPEG kualitas35 masih salah pada city. Grayscale WebP, EXIF, dark-readable, blur berat, glare menutupi given name, crop kehilangan given name, blank, passport, dua credential, file korup dan GIF diperiksa dengan kriteria berbeda. Kriteria blur/glare/crop menguji review dan tidak mengarang nama yang tertutup; bukan akurasi teks sempurna. [Dua probe brightness/shadow](followup/state-audit-api-lighting-scenarios.json) lulus2/2. Variasi tersebut memakai renderer fiktif yang sama; tidak ditambahkan menjadi kartu nyata atau kartu independen di inventory. Input low-resolution/scene nyata dan device camera yang belum ada tetap menjadi gap.

**Verifikasi kode:** 657 pytest +25 subtests; Ruff; frontend lint/typecheck;32 Playwright contract tests lulus. Contract tests memakai mocks/fixture sesuai tujuannya dan tidak diklaim sebagai akurasi OCR. Pengujian OCR aktual tidak seluruhnya lulus: kegagalan nama/kompresi dan timeout di atas tetap dilaporkan. [Ledger field](followup/state-audit-error-ledger.json) menyimpan27 ketidakcocokan pada8 input utama, termasuk emisi raw locality yang tidak sesuai slot semantik.

## Retry dan rincian tahap

Request dengan lebih dari satu panggilan model: baseline **8/45 (17.78%)**, final **7/45 (15.56%)**. Ini berbeda dari total panggilan ulang16→12. Waktu tahap berikut berasal dari45 input final direct-service; primary_ocr mencakup load pada input cold, sedangkan retry OCR berada pada tahap recovery/attribute/model-consensus terkait. Nilai p95 setiap tahap tidak boleh dijumlahkan menjadi p95 total.

| Tahap | p50 | p95 |
| --- | --- | --- |
| admission | 0.00 ms | 0.00 ms |
| attribute_recovery | 1.77 ms | 2.90 ms |
| decode_preprocess | 10.84 ms | 15.00 ms |
| document_region | 3.71 ms | 6.13 ms |
| image_crops | 20.38 ms | 25.14 ms |
| layout_extraction | 4.44 ms | 6.48 ms |
| primary_ocr | 2094.98 ms | 2526.84 ms |
| prior_and_name_reconciliation | 0.59 ms | 0.71 ms |
| robust_recovery | 0.02 ms | 3055.16 ms |
| secondary_ocr_and_consensus | 0.01 ms | 0.01 ms |
| validation_assessment_and_diagnostics | 0.36 ms | 0.44 ms |

## Bukti yang masih diperlukan dan batas klaim

Tidak satu pun dari50 state+DC telah diuji dengan foto nyata berizin dalam task ini; jumlah yurisdiksi dengan bukti tersebut **0**. Satu desain specimen resmi CA tersedia tetapi belum mempunyai transkripsi human_verified. Empat puluh yurisdiksi tidak mempunyai gambar sumber yang terdaftar sama sekali; MD mempunyai draft, bukan GT siap benchmark. Current scored coverage10 state sepenuhnya sintetis, sedangkan browser MD dan CA specimen adalah bukti UI/API unscored.

Matriks menyediakan baris dan daftar kondisi kurang untuk seluruh51 wilayah. Koleksi berikutnya memerlukan izin evaluasi/retensi, pengenalan desain/versi dari otoritas penerbit, foto jelas dan variasi rotasi/perspektif/cahaya/bayangan/glare/blur/resolusi/kompresi/crop/latar, serta pemisahan card/identity groups antar development-validation-holdout. Driver License front tetap terpisah dari state ID, learner permit dan belakang/barcode. RealID/under21 visual memerlukan detektor dan referensi tambahan; tidak dapat divalidasi oleh label teks atau slot schema.

[Dataset readiness dan rencana koleksi](../data/DATASET_READINESS.md) memberi kuota pilot dan review/adjudication manusia. [Training readiness](../ai/TRAINING_READINESS.md) menetapkan izin training terpisah, transkripsi/box dan split guards. Tidak ada training atau kalibrasi yang dilaporkan berhasil tanpa datanya. Threshold acceptance harus dipilih pada validation set, dibekukan lalu diuji pada holdout baru; jangan menolak hampir semua input dan mengklaim precision99% dari denominator accepted nol.

**Target99% field dan99% dokumen lengkap belum tercapai.** Beberapa field memperoleh100% pada cohort kecil, tetapi tidak memenuhi bukti statistik/populasi untuk seluruh desain/state. Hasil ini membuktikan perbaikan regression yang terukur, kesiapan alat evaluasi dan gap yang dapat ditindaklanjuti; belum membuktikan semua foto SIM dapat terbaca atau aman diterima otomatis.
