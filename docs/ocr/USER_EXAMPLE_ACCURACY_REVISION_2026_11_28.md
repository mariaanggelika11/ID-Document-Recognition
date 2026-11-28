# Perbaikan akurasi dari contoh pengguna — 28 November 2026

Pada tiga file Driver License asli yang sesuai screenshot, penyebab utamanya adalah pemetaan label/nilai dan kebijakan reread yang belum mencakup field opsional/alamat. Beberapa teks sudah dibaca OCR tetapi tidak dikembalikan sebagai field; satu nilai bahkan dipilih dari baris tetangga karena skornya lebih tinggi. Perbaikannya diuji dari file asli, parser, pipeline gambar penuh dan browser.

Sesuai jawaban pengguna, scope tetap **US Driver License front only**. Virginia Identification Card tetap di luar scope dan sekarang dijelaskan sebagai jenis tidak didukung, sehingga tidak tampil seperti kegagalan membaca SIM.

## Hasil pada file contoh yang sama

| Contoh | Sebelum: field terisi | Sesudah | Perubahan |
| --- | --- | --- | --- |
| Maryland pertama, JPEG678×452 |10|14|Issue date, city, address state dan ZIP dipulihkan.|
| Virginia Driver License, JPEG552×362 |14|17|Sex, height dan DD kini dibaca. Endorsement salah dari baris tetangga diperbaiki menjadi kode yang benar pada gambar.|
| Maryland kedua, WebP1174×660 |14|14|Nama, tanggal dan alamat yang sudah terisi dipertahankan.|
| Virginia Identification Card |0|0|Ditandai State identification card / Outside the supported document type; tidak dianggap SIM dengan enam field wajib hilang.|

Field count adalah jumlah nilai API termasuk atribut tambahan; angka di header UI hanya menghitung field penting. Bertambahnya jumlah field tidak dengan sendirinya membuktikan semuanya benar. Nilai lama dipertahankan pada contoh, kecuali endorsement Virginia yang sengaja diperbaiki berdasarkan label dan OCR sumbernya. Berkas dan label contoh pengguna belum mempunyai provenance/ground truth human_verified; hasil ini adalah diagnosis kasus, bukan persentase akurasi foto nyata. Gambar asli tidak disalin ke repository publik atau dipakai training. [Ringkasan tanpa nilai identitas](followup/user-example-revision-cases.json).

## Kekurangan yang ditemukan dan perbaikannya

| Lapisan | Temuan berbasis bukti | Perbaikan |
| --- | --- | --- |
|Parser alamat|OCR locality mempertahankan kota dan ZIP, tetapi menyisipkan tanda hubung antara state dan ZIP. Pola sebelumnya hanya menerima spasi.|Terima separator state–ZIP yang teramati, tanpa mengubah huruf kota/digit ZIP atau memakai issuer sebagai address state.|
|Geometri alamat|Locality yang benar bisa hilang ketika span digabung dengan label tetangga, atau komponennya turun satu baris.|Pertahankan prefix locality yang lengkap dan continuation satu baris dengan batas kolom/label yang ketat.|
|Label tanggal|Dua label berada dalam satu box OCR: Endorsements dan Date of issue. Tanggal terbaca, namun box ambigu menghalangi asosiasi.|Satu crop hipotesis dari label; OCR nyata harus membaca ulang label tepat dan tanggal valid. ROI mencakup seluruh box tanggal yang teramati, menolak konflik dan tidak memotong digit. Box hipotesis tidak dijadikan evidence palsu.|
|Label bernomor|15Sex,16Height dan5DD menempel pada nomor referensinya.|Kenali ref+word label yang eksplisit dalam konteks SIM yang telah ditetapkan, lalu validasi nilai bertipe. Ref tambahan weight/eyes/hair memakai guard yang sama. Nomor saja tidak boleh menebak field/nama.|
|Batas antarbaris|Box Restrictions bertumpang tindih beberapa piksel dengan nilai NONE. Guard lama gagal menganggapnya pembatas; NONE mengalahkan endorsement S yang sudah benar karena confidence lebih tinggi.|Gunakan urutan pusat label kuat dan overlap kolom untuk mempertahankan barrier meskipun tepi box bertumpuk. Skor OCR tinggi tidak mengalahkan label pembatas.|
|Kebijakan retry|Jalur lama berhenti setelah lima slot identitas tersedia; alamat rusak/issue date opsional bisa tertinggal.|Tambahkan satu reread region alamat dan satu date-label reread terarah, memakai budget bersama maksimal7 panggilan dan deadline10s. Foto yang sudah lengkap melewati jalur tambahan ini.|
|Word spacing|Enam locality pada fixture cahaya simulasi kehilangan semua spasi. Parser sengaja tidak memotong nama kota untuk menebak state.|Recognizer alternatif lokal membaca crop piksel asli; city/state/ZIP hanya diambil bila ketiga komponen kuat dan urutan karakter sama dengan baris primer. Word breaks berasal dari OCR ulang, tidak dari kamus kota.|
|Presentasi|Semua ketidakpastian tampak sebagai Review, termasuk nilai yang benar; UNKNOWN selalu berjudul Driver license.|Tampilkan alasan review, komponen alamat yang belum terselesaikan, heading netral untuk unknown dan penjelasan khusus tipe di luar scope. Status dan warning API/JSON tidak dilonggarkan.|

## Uji regresi gambar yang dapat dibandingkan

Cohort tetap45 gambar sintetis /27 kartu fiktif /13 layout skematis dari10 yurisdiksi. Hash gambar, truth dan manifest sama seperti run sebelumnya. Dataset telah digunakan untuk pengembangan; ini bukan holdout independen. Dua model lokal tetap yang sama: PP-OCRv5_mobile_det dengan primary en_PP-OCRv4_mobile_rec dan alternate en_PP-OCRv5_mobile_rec. Tidak ada training, provider baru, enhancement generatif atau response cache identitas.

| Metrik | Sebelum revisi ini | Setelah |
| --- | --- | --- |
|Canonical exact per field|356/377 (94.43%)|375/377 (99.47%)|
|Strict raw per field|356/377 (94.43%)|375/377 (99.47%)|
|Dokumen lengkap termasuk alamat|33/45 (73.33%)|38/45 (84.44%)|
|Field readable yang hilang|18|0|
|Nilai salah tetap dikeluarkan|3|2|
|Emisi pada field not_printed|6|0|
|Auto-accept / review|0/45 /45/45|0/45 /45/45|
|Error / timeout|0/45|0/45|
|Backend p50 / p95|2.161s /5.782s|2.388s /5.779s|
|Total panggilan model|57|63|

Lima dokumen membaik dan tidak ada dokumen yang sebelumnya benar menjadi salah. Lima full-name-only references tetap tidak mempunyai anotasi given/family terpisah; tetap masuk denominator45 dan tidak dihitung sukses. Dua kasus lain masih salah pada aksen given names. Conditional score pada reference yang lebih mudah tidak menggantikan denominator tersebut. Supplement3 kartu /58 field tetap 58/58 (100.00%), dinilai terpisah dari45 gambar.

| Field | Sebelum | Setelah |
| --- | --- | --- |
| license_number | 45/45 (100.00%) | 45/45 (100.00%) |
| given_names | 25/27 (92.59%) | 25/27 (92.59%) |
| first_name | 13/13 (100.00%) | 13/13 (100.00%) |
| last_name | 40/40 (100.00%) | 40/40 (100.00%) |
| date_of_birth | 45/45 (100.00%) | 45/45 (100.00%) |
| expiration_date | 45/45 (100.00%) | 45/45 (100.00%) |
| street_address | 36/37 (97.30%) | 37/37 (100.00%) |
| city | 31/37 (83.78%) | 37/37 (100.00%) |
| state | 30/36 (83.33%) | 36/36 (100.00%) |
| zip_code | 31/37 (83.78%) | 37/37 (100.00%) |
| address_line_2 | 4/4 (100.00%) | 4/4 (100.00%) |

Point estimate field99,47% hanya berlaku pada regression sintetis ini. Batas bawah interval cluster95% masih di bawah99%, ukuran kelompok kecil dan datanya terekspos. Dokumen lengkap84,44% dan foto nyata belum memenuhi bukti99%. Accepted precision tidak terdefinisi karena tidak ada dokumen accepted; nol accepted error tidak sama dengan precision100%.

[Paired45](followup/example-revision-final-paired-main45.json), [paired supplement](followup/example-revision-final-paired-attributes3.json), [current matrix51](../coverage/jurisdiction-matrix.md) dan [inventory tanpa nilai identitas](../data/jurisdiction-dataset-manifest.json) memisahkan source kinds/cohort/registered/implemented/tested/validated. Scored source final48 gambar tetap sintetis; foto kamera/scan nyata berizin dengan label manusia masih0, yurisdiksi tervalidasi0. Empat contoh pengguna disimpan terpisah sebagai unverified, tidak dipromosikan menjadi specimen resmi atau benchmark nyata.

## Browser, safety dan keterbatasan tersisa

Lima analisis browser aktual memakai empat file pengguna (input pertama diulang): **5/5 result visible, nol timeout/error, nol JavaScript error, nol perbedaan nilai API→editor UI→JSON**. Tidak ada anotasi yang dinilai sebagai akurasi pada probe ini. Signed correction, raw/original/evidence preservation, JSON, crop decoding dan koordinat ikut dicek; koreksi tidak masuk metrik prediksi. [Bukti browser tersanitasi](followup/user-example-revision-browser.json). P50 Analyze→visible 2.782s; p95 4.892s; max 5.166s, hanya n5 dan bukan SLA. Kamera fisik belum diuji.

Dua safety images authored tanpa state alamat—kota yang berakhiran ND menyatu dengan ZIP—tetap menghasilkan state kosong; tidak ada pemotongan ND dari nama kota atau issuer fill. Ini pemeriksaan kesalahan berbahaya, bukan keberhasilan ekstraksi semua komponen. [Safety probe](followup/example-address-safety-final.json).

[Stress API aktual](followup/user-example-revision-stress.json) lulus11/12 kriteria. JPEG quality35 masih salah membaca city; kriterianya tidak diubah agar lulus. Blur berat, glare/crop yang menutupi given name, blank, passport, dua credential, PNG korup dan GIF tetap diuji dengan kriteria review/penolakan masing-masing. Hasil tersebut tidak dianggap akurasi teks sempurna. Model call count57→63 menunjukkan biaya reread terarah; median total bertambah pada run ini, sementara p95 sekitar5,78s. Target p50≤2s/p95≤5s belum konsisten dan benchmark dilakukan pada satu host/concurrency satu.

Keterbatasan yang masih terlihat: dua nama beraksen pada regression dan city JPEG terkompresi; Restrictions T kecil pada Maryland kedua belum ditangkap oleh deteksi/label OCR primer. Field itu tetap tidak diisi. Kelanjutan peningkatan membutuhkan label/word recognition yang lebih baik dan evaluasi berizin dengan transkripsi manusia, bukan penebakan nilai dari layout/kota/nama. Review tetap diperlukan.

## Source, pengujian dan reproduksi

Revision `2026-11-28-locality-labeled-reading-4`; source sebelum `f2755e54804726a86cdcfad6dafa98d569ff9b420e808e2cf6bc191f59bdd6dc`, source sesudah `ff5077ae2f787fe16558c3a7d39561b8a9c7464fe6ee9af2d0d6657b4d81554a`. Snapshot source hanya app/profiles tanpa .env. Git HEAD30832cc4596e27e10548bbf7efc746c3cb1df527 tetap menjadi commit dasar; hasil revisi berada pada working tree development. Snapshot user-case source dan image SHA disimpan private. Tidak ada perubahan gambar asli, publikasi nilai identitas atau penggunaan training.

Validasi: **800 pytest +25 subtests**, Ruff, frontend lint/typecheck/production build, dan **36 Playwright contract tests** lulus. Contract tests adalah fixture/mocks sesuai fungsi; bukti OCR berasal dari model aktual dan file bytes. Pengujian OCR aktual tidak semuanya sempurna sebagaimana kegagalan di atas. Percobaan intermediate tetap disimpan dengan hash masing-masing, tidak digabung sebagai fresh holdout.

Perubahan utama: [address parser](../../backend/app/extraction/address_blocks.py), [bounded address reread](../../backend/app/ocr/address_recovery.py), [label/date reread](../../backend/app/ocr/labeled_recovery.py), [label/ref handling](../../backend/app/extraction/labels.py), [geometry barriers](../../backend/app/extraction/spatial.py), [recognition policy](../../backend/app/services/recognition.py), [scope metadata](../../backend/app/services/document_scope.py), [review/heading/address presentation](../../frontend/lib/result-presentation.ts).

```sh
.venv/bin/pytest -q backend/tests evaluation/tests
.venv/bin/ruff check backend/app backend/tests backend/scripts evaluation
.venv/bin/python backend/scripts/diagnose_user_examples.py --cases artifacts/private/example-revision/cases.json --app-root backend --output-dir artifacts/private/example-revision/rerun-examples
.venv/bin/python -m evaluation.diagnose artifacts/private/state-audit/full-regression-v2.dataset.json --app-root backend --output-dir artifacts/private/example-revision/rerun45 --report docs/ocr/followup/rerun45.json
.venv/bin/python -m evaluation.coverage_matrix --evidence artifacts/private/example-revision/coverage-evidence-final.json --output-dir docs/coverage --public-manifest docs/data/jurisdiction-dataset-manifest.json
```

Gunakan output directory baru. Script kasus pengguna memverifikasi image SHA, memanggil OCR hanya dengan bytes/MIME/random request ID dan menyimpan evidence/diagnostics secara private. Nilai referensi tidak dimasukkan ke proses OCR. Layanan lokal dikembalikan ke default30 request/menit setelah probe1000/menit yang terkontrol; concurrency dan budget OCR tidak diubah untuk meluluskan tes.
