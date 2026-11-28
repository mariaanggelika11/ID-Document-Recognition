# Audit ID Document Recognition — 28 November 2026

Perubahan source lokal telah diimplementasikan dan diuji dengan OCR yang sebenarnya. **Target otomatisasi 99% belum tercapai; akurasi pada foto asli lintas negara bagian belum dapat diverifikasi.** Semua layout produksi masih generik dan belum terkalibrasi, sehingga hasil tetap memerlukan review. Target waktu p50 2 detik juga belum tercapai pada CPU pengujian.

Tidak ada provider baru, inferensi cloud, atau pemrosesan generatif untuk mengubah karakter identitas. Perubahan audit ini belum di-push atau di-deploy.

## Lingkungan dan deployment yang diperiksa

- Repository lokal: branch `development`, dasar commit `30832cc4596e27e10548bbf7efc746c3cb1df527`, dengan perubahan lokal sebelumnya yang dipertahankan.
- Pemeriksaan read-only `git ls-remote` pada [repository development](https://github.com/mariaanggelika11/ID-Document-Recognition/tree/development) mengembalikan commit yang sama.
- [Deployment publik](https://scandriverlicense.bulmar.tech/) merespons dan berjudul Clearline. `GET /api/capabilities` HTTP200 melaporkan `2026-11-25-small-attributes-2`, 51 registry entries, `validated_jurisdictions=[]`, `scores_calibrated=false`, dan tanpa persistence.
- Source lokal terbaru melaporkan `2026-11-28-audit-budget-names-1`. Pengujian setelah perbaikan dalam laporan ini menggunakan **localhost**, bukan versi publik lama. Environment server, hardware produksi, restart produksi, dan performa jaringan produksi tidak tersedia untuk inspeksi langsung.
- Hardware lokal: macOS27.2.1 arm64, 18 logical CPU, RAM48GiB, `OCR_DEVICE=cpu`.

| Komponen | Versi aktual / peran |
|---|---|
| Next.js / React / TypeScript | 16.4.6 / 19.3.1 / 5.9.3; browser, proxy, review |
| FastAPI | 0.165.0; service OCR dan signed correction |
| PaddleOCR / PaddlePaddle / PaddleX | 3.7.0 / 3.0.0 / 3.7.2 |
| Deteksi teks | `PP-OCRv5_mobile_det` |
| Pengenalan utama | `en_PP-OCRv4_mobile_rec` |
| Pengenalan alternatif | `en_PP-OCRv5_mobile_rec`, kini adaptif |
| OpenCV / Pillow / NumPy | 4.10.0.84 / 13.0.0 / 2.2.6 |

Model berasal dari cache lokal yang sudah tersedia. Tidak ada LLM/vision-language model yang memahami seluruh kartu; pengenalan teks menggunakan model neural, sedangkan pemetaan identitas menggunakan label, geometri, kandidat, dan validasi. Karena itu teks OCR yang benar belum otomatis menjadi field yang benar.

## Alur aktual dan akar masalah yang diperbaiki

1. **Acquisition:** upload/kamera membuat preview; OCR hanya berjalan setelah klik Analyze document. Upload asli dikirim agar EXIF/detail tidak hilang. Capture tetap mengambil frame video tanpa menunggu native still-camera API. Kamera fisik dan kualitas optiknya tidak diuji pada audit ini.
2. **Decode/preprocessing:** JPEG/PNG/WebP diverifikasi terhadap konten; batas 10 MiB, 20 juta piksel, dimensi minimum 160. EXIF diterapkan, transparansi dipadukan dengan putih, sisi terpanjang awal dibatasi 1800px. Gambar asli dan homografi tetap tersedia untuk crop native dan pemetaan koordinat.
3. **OCR dan ekstraksi:** satu primary pass; pemetaan label/geometri menghasilkan kandidat bertipe. Rotasi, crop, peningkatan kontras, atribut pendek, atau model alternatif hanya dijalankan bila diperlukan dan anggaran masih cukup. Tidak menjalankan seluruh filter pada setiap foto.
4. **Validasi/API:** tanggal memakai konteks MDY lisensi AS dan validasi kalender; nomor tetap string. Issuer berasal dari header kartu, berbeda dari state alamat. Skor OCR mentah dan association score tidak disebut sebagai persentase akurasi. Hasil ditandatangani untuk koreksi.
5. **UI/koreksi:** bentuk respons diperiksa sebelum render. Preview, field, compact JSON, dan crop diuji terhadap respons sebenarnya. Koreksi mempertahankan raw OCR, original value, evidence dan token baru; tidak ada penyimpanan database. Ekspor/session merupakan kemampuan yang tersedia.

| Masalah dan bukti reproduksi | Perbaikan / lokasi |
|---|---|
| `FIRST NAME` + `AMINA` + `ORGAN DONOR` menjadi `AMINA ORGAN DONOR` | [candidates.py](../../backend/app/extraction/candidates.py): menolak legenda dokumen multiword di dalam kandidat nama; tidak menggunakan daftar nama orang/state untuk menebak nama |
| Label GIVEN NAMES tinggi10px dan nilai tinggi24px dengan jarak35px menghasilkan kosong | [spatial.py](../../backend/app/extraction/spatial.py): normalisasi gap nama memakai tinggi nilai dengan batas2× label; pembatas kolom dan label di antaranya tetap berlaku |
| Kandidat lebih panjang bisa dipromosikan tanpa bukti token yang sama; evidence kandidat konflik ikut menjadi evidence nilai terpilih | Kandidat pelengkap harus memiliki token sumber yang sama dan geometri satu baris; konflik tetap memicu review dan tersedia di diagnostics, tetapi tidak menjadi provenance nilai terpilih. Inline span berhenti pada token sebelum label berikutnya |
| Paspor dengan SURNAME/GIVEN NAMES menghasilkan UNKNOWN tetapi masih mengisi nama dan tanggal | [document_reading.py](../../backend/app/services/document_reading.py): marker jenis dokumen yang eksplisit tidak didukung mengosongkan field endpoint SIM. Raw evidence dipertahankan. Retry tidak boleh menghilangkan judul paspor lalu mengimpor field kembali. UNKNOWN karena judul SIM tidak terbaca tetap dapat mempertahankan kandidat parsial |
| Foto dua kartu dipotong menjadi kartu terbesar sebelum OCR; kartu lain hilang | [images.py](../../backend/app/preprocessing/images.py): jika terdapat beberapa quad terpisah yang masuk akal, crop awal ditunda. Bentuk persegi saja tidak membuktikan dua identitas. OCR harus mengonfirmasi dua region; setelah terkonfirmasi, kind UNKNOWN, field/issuer kosong dan warning `MULTIPLE_DOCUMENT_REGIONS` |
| Pembacaan crop dan alternatif tetap berjalan meskipun semua critical values kuat/utuh | [recognition.py](../../backend/app/services/recognition.py): pemeriksaan kelengkapan/bukti sebelum reread, termasuk setelah koreksi rotasi. Model alternatif tersedia dengan policy `adaptive`; policy `always` tetap tersedia untuk eksperimen terkontrol |
| Timeout90s, budget hanya jumlah call, sebagian reread atribut melewati budget | [robust_recognition.py](../../backend/app/services/robust_recognition.py), [middleware.py](../../backend/app/security/middleware.py), [main.py](../../backend/app/main.py): deadline sejak admission sebelum multipart; cap 10s termasuk upload/admission/fallback. Semua inference melalui budget bersama, maksimal 7 call dan maksimal 2 short-attribute refinements; estimasi biaya call sebelumnya mencegah retry yang diperkirakan melampaui waktu |
| HTTP200 dengan JSON salah dapat crash; loading/review tidak memiliki watchdog; respons lama berpotensi menyentuh hasil baru | [recognition-response.ts](../../frontend/lib/recognition-response.ts), [ocr-workspace.tsx](../../frontend/components/ocr-workspace.tsx): validasi struktur/enums, watchdog 15s untuk fetch+body, guard klik ganda/generation/cancel, penggantian file saat request lama berjalan, edits tetap tersedia ketika review gagal |
| Evaluator critical memakai expiry dan mengabaikan issuer; anotasi parsial berpotensi mendapat kredit | [metrics.py](../../evaluation/metrics.py): kontrak target baru memakai five critical slots yang diminta, memisahkan extraction dari automation, memasukkan review/timeout/annotation gaps ke denominator, dan menambahkan p99 serta grouping |

Semantik nama: `given_names` menyimpan seluruh nama yang tercetak di label tersebut; `first_name` mengikuti label first/FN, bukan potongan pertama dari full name. `middle_name` dipisahkan hanya jika ada bukti terpisah. `full_name` dipertahankan utuh. Perbaikan sebelumnya untuk full name + family name yang diamati secara independen tetap digunakan: sisa batas kata persis dapat menjadi given names dengan status review; karakter/suffix ambigu tidak ditebak.

## Bukti akurasi dan keterbatasan benchmark

Semua pengujian gambar di bawah memakai **gambar sintetis development yang ditulis sendiri, tanpa portrait/identitas asli**, bukan holdout. Enam label state dalam fixture adalah CA,NY,FL,TX,WA,VA; layout bersifat skematis dan bukan reproduksi enam desain resmi. Empat augmentasi per identitas tetap berada dalam satu `subject_group` development. Tidak ada data validation/holdout independen yang tersedia dan tidak dilakukan klaim seolah sudah ada.

Konfigurasi pengujian lokal dibekukan sebelum rerun akhir 24 gambar; hash seluruh source Python dan profile tersedia dalam [audit-robustness-after.json](before-after/audit-robustness-after.json), dengan `source_unchanged_during_run=true`. Uji baru yang menemukan bug adalah development feedback, bukan holdout yang tidak pernah dipakai tuning.

| Pengukuran | Hasil akhir24 gambar |
|---|---:|
| Semua field beranotasi + issuer/type benar sekaligus | 24/24 |
| Printed field exact match | 120/120 |
| Field nama, termasuk full name/suffix | 48/48;0 character errors |
| License number / DOB / expiry / issuer | masing-masing24/24 |
| First name / given names / family name | 8/8;12/12;20/20 |
| Full name / suffix | masing-masing4/4 |
| Critical extraction yang dapat dibuktikan lengkap | **20/24 (83,33%)** |
| Critical-document automatic accuracy | **0/24 (0%)** |
| Automatic acceptance coverage | **0/24 (0%)** |
| Automatic acceptance precision | **null**, tidak ada dokumen diterima otomatis |
| Review / timeout / processing failure | 24/24;0/24;0/24 |
| Perlu foto ulang pada suite 24 / high-confidence automatic error | 0/24; **null**, tidak ada accepted samples |
| Field kosong pada120 field tercetak beranotasi / partial menurut anotasi tersebut | 0/120;0/24 |

Empat kasus VA hanya mencetak full name. Anotasi tidak menentukan first/given dan family secara independen, sehingga evaluator menandainya **incomplete critical annotations**, tetap menghitungnya dalam24denominator, dan tidak menganggap full name sebagai bukti kedua komponen benar. Angka120/120 tidak menghapus gap tersebut. Semua layout generik tetap membutuhkan review, sehingga nilai exact yang benar tidak memperoleh kredit otomatisasi.

[Laporan strict metrics](before-after/audit-strict-metrics.json) memuat per-field, state/layout, kualitas, split, timeout, review, acceptance dan resource. Interval critical-document melakukan bootstrap seluruh identitas, bukan menganggap empat augmentasi independen. Dengan hanya6 group, interval exact20/24 adalah sangat lebar `[0.50,1.00]`; interval bootstrap yang degenerat bernilai null. Wilson per-field dalam JSON bersifat deskriptif dan tidak membuktikan akurasi populasi99%.

### Baseline yang benar-benar diukur

- Cohort performa yang identik:1cold +8warm request,4 gambar/identitas unik (dua pengulangan warm per gambar). Sebelum dan sesudah: **45/45 field tercetak +9/9issuer benar**, review9/9, auto-accept0/9, timeout0/9. Tidak ada peningkatan akurasi yang diklaim pada cohort yang memang sudah benar.
- Dua reproduksi parser yang dicatat sebelum perubahan: nama donor yang tergabung dan gap label kecil. Sebelum0/2 sesuai, sesudah2/2 sesuai. Ini tes Evidence/parser, **bukan dua foto OCR asli**; [bukti](before-after/audit-parser-regressions.json).
- Probe input12 kasus: pada pertengahan audit **10/12**, setelah memperbaiki paspor dan multicard **12/12**. Baseline ini khusus sebelum dua hardening tersebut, bukan snapshot seluruh pipeline awal. [Sebelum](before-after/audit-input-scenarios-before.json), [sesudah](before-after/audit-input-scenarios.json).
- Snapshot source pre-audit lengkap tidak tersimpan. Tidak dibuat angka before24 gambar yang tidak pernah dijalankan pada snapshot itu. Hasil24akhir merupakan regression suite terpisah, bukan perbandingan berpasangan24 sebelum/sesudah.

Probe 12 memakai JPEG quality35, grayscaleWebP, EXIF6, gambar gelap yang masih terbaca, blur berat, glare menutup given name, crop yang membuang given name, blank, paspor dengan given names, dua kartu, corruptPNG, dan GIF tidak didukung. Empat kasus readable diperiksa terhadap field dan issuer. Gambar dengan given name tertutup/terpotong harus menjaga nama itu kosong. Unreadable cases memeriksa perilaku review, bukan dihitung sebagai nilai yang berhasil diekstrak. Tiga kasus negatif harus UNKNOWN tanpa identity fields. Corrupt/GIF harus mengembalikan kode penolakan yang tepat.

Tambahan [dua probe pencahayaan](before-after/audit-lighting-scenarios.json) menguji gambar terlalu terang yang teksnya masih terbaca dan bayangan tidak merata: **2/2 lulus**, masing-masing lima field dan issuer sesuai. Keduanya dilaporkan terpisah dari perbandingan matched 12 dan benchmark 24; tidak menjadi dua identitas independen tambahan.

## Performa dan anggaran waktu

Pengujian serial actual CPU OCR memakai cache file model yang sudah terpasang, tanpa response cache. Tiap gambar tetap diproses ulang. Model dipakai kembali selama proses hidup. Cold berarti request inference pertama dalam proses baru; bukan download model atau durasi instalasi/import seluruh environment. Percentile menggunakan interpolasi linear `(n-1)*q`.

| Cohort matched | Sebelum | Sesudah |
|---|---:|---:|
| Cold1 request | 7377,18ms | 3237,15ms |
| Warm8 p50 | 6351,48ms | 2425,12ms |
| Warm8 p95 | 8958,46ms | 4511,80ms |
| Warm8 p99 | 8961,63ms | 4513,36ms |
| Normal warm6, clean + camera_light p50 | 6267,85ms | 2371,89ms |
| Normal warm6 p95 | 6412,66ms | 2462,41ms |
| OCR call total9 request | 27 | 11 |

Durasi backend ini belum memasukkan browser/network. Cohort warm8 sesudah memenuhi 5s p95 pada sampel kecil ini; normal p50 masih di atas2s. Pada suite 24 kondisi yang lebih luas, p95 backend sekitar5,85s dan p99 sekitar7,21s: performa cohort kecil tidak boleh digeneralisasi ke semua foto. Stage timing, CPU dan observed RSS ada dalam [audit performa](PERFORMANCE_DEADLINE_AUDIT.md) dan [JSON before](before-after/audit-performance-before.json)/[after](before-after/audit-performance-after.json). Tidak ada klaim penghematan memori.

**Batas 10 detik:** admission/upload dan penantian respons OCR dibatasi deadline bersama. Retry berhenti bila sisa waktu diperkirakan tidak cukup; hasil parsial yang masih berguna dapat dikembalikan dengan review. Native Paddle inference dalam thread tidak dapat dihentikan dengan aman saat sedang berjalan. Jika deadline habis, request dapat menerima 504 sementara satu native call masih menyelesaikan pekerjaannya; slot dipertahankan sampai benar-benar selesai sehingga tidak menumpuk pekerjaan baru. Karena itu **hard termination komputasi <=10 s belum dijamin**. Untuk memenuhi batas komputasi mutlak diperlukan worker process terisolasi yang dapat dihentikan/restart, beserta pengujian startup/recovery. Angka pengukuran normal tidak membuktikan hard deadline pada hang native.

### Browser asli dan request bersamaan

[Browser end-to-end tanpa mock](before-after/audit-real-browser.json): **9/9 alur lulus**, terdiri dari satu cold request dan delapan warm request pada empat fixture yang sama dengan cohort performa. Pengukuran dimulai pada event klik Analyze dan berakhir ketika hasil DOM mencapai frame render berikutnya; mencakup upload, proxy, backend, dan React. API, field form, compact JSON, issuer heading/code dan document type cocok dengan anotasi/response. Sembilan signed corrections diterima backend dengan raw/original/evidence tetap utuh; sembilan crop Document memiliki dimensi piksel dan koordinat yang sesuai. Tidak ada browser error, timeout, atau verification failure. Kamera fisik tidak digunakan.

| Klik sampai hasil terlihat | Hasil |
|---|---:|
| Cold, n=1 | 3263 ms |
| Warm, n=8, p50 / p95 / p99 | 2447,50 / 4598,30 / 4598,86 ms |
| Normal warm, n=6, p50 / p95 | 2398,00 / 2497,75 ms |

Untuk normal warm pada sampel ini, **p50 <=2 detik belum tercapai**, sedangkan p95 <=5 detik tercapai pada cakupan kecil tersebut. Tidak ada baseline browser pre-audit, sehingga tidak dibuat klaim percepatan browser before/after. Semua sembilan hasil tetap memerlukan review.

[Uji concurrency API asli](before-after/audit-service-concurrency.json) memakai dua identitas berbeda dan kapasitas satu worker. Satu request selesai 200 dalam 2360,85 ms, satu ditolak 429 `OCR_BUSY` dalam 6,09 ms. Dua request pemulihan berikutnya selesai 200 dengan identitas masing-masing benar dan request ID baru. Ini membuktikan admission/recovery/isolation pada probe tersebut, bukan throughput produksi banyak pengguna. Pengujian unit terpisah memverifikasi slot tetap tertahan ketika native call melewati timeout.

## Pengujian, cara mengulang, dan gap yang tersisa

Verifikasi akhir lokal: **408 pytest checks** (390 backend +18 evaluator),2 subtests; Ruff backend/evaluation lulus. Frontend lint/typecheck/build lulus; **26 Playwright contract/failure tests** lulus. Mock OCR dipakai pada contract/failure tests ini dan tidak menjadi angka akurasi model.

Pengujian unit/contract mencakup Unicode/apostrof/hyphen/suffix, nama terfragmentasi/bertumpuk/kolom kosong, issuer berbeda dengan alamat, leading zeros, pemisahan tanggal, transform/rotasi90°/180°/270°, EXIF, decode korup/batas ukuran, kegagalan model/retry, deadline sebelum decode/inference/multipart, capacity retention, signed correction/tampering, JSON/network timeout, double-click, pergantian file, respons terlambat, permission kamera dan edit yang tidak hilang. Regresi negatif actual OCR di atas dilaporkan terpisah.

Jalankan dari root proyek setelah setup lokal:

```sh
.venv/bin/pytest -q backend/tests evaluation/tests
.venv/bin/ruff check backend evaluation
npm --prefix frontend run lint
npm --prefix frontend run typecheck
npm --prefix frontend run build
PLAYWRIGHT_CHROMIUM_EXECUTABLE='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' npm --prefix frontend run test:e2e
npm start
# Biarkan terminal aplikasi terbuka; benchmark dijalankan dari terminal kedua.
```

Benchmark serial; jangan menjalankan inference/build berat secara bersamaan dengan pengukuran latency:

```sh
.venv/bin/python backend/scripts/check_performance.py --report /private/tmp/performance.json
.venv/bin/python backend/scripts/check_robustness.py --reuse-fixtures \
  --predictions-dir /private/tmp/audit-predictions --report /private/tmp/robustness.json
.venv/bin/python -m evaluation.adapt_robustness \
  --predictions-dir /private/tmp/audit-predictions \
  --output-manifest /private/tmp/audit-eval/manifest.json --report /private/tmp/strict.json
.venv/bin/python backend/scripts/check_audit_scenarios.py --report /private/tmp/input-probes.json
.venv/bin/python backend/scripts/check_audit_scenarios.py --lighting-only --report /private/tmp/lighting-probes.json
.venv/bin/python backend/scripts/check_service_concurrency.py --report /private/tmp/concurrency.json
```

Untuk browser asli dari direktori `frontend/`, dengan backend baru yang belum menjalankan inference:

```sh
PLAYWRIGHT_CHROMIUM_EXECUTABLE='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' \
node scripts/measure-real-analysis.mjs --base-url http://127.0.0.1:3000 \
  --fixtures ../backend/tests/fixtures/robustness --runs 2 --cold-start-confirmed \
  --report /private/tmp/browser.json
```

`--cold-start-confirmed` hanya benar setelah restart worker yang belum dipakai. Report benchmark berisi konfigurasi model, call budget, phase, hash input/source dan stage duration. Jangan menyalin environment secret ke report. Prediksi mentah dan input probe tetap berada di temporary directory; artifact dalam repo menggunakan data sintetis.

Prioritas tersisa:

1. **Data dan 99%:**0 foto asli berizin,0 desain resmi tervalidasi,0 validation/holdout independen. Diperlukan raw upload/camera yang berizin per desain/generasi, provenance/permission, anotasi critical/readability sebelum inference, dan pemisahan subjek untuk development/validation/test. Registry 51 tidak berarti51 state akurat. Threshold acceptance baru boleh dipilih pada validation dan diuji sekali pada holdout.
2. **Nama yang tidak memiliki bukti komponen:** full name saja tetap utuh; tidak menjanjikan pembagian first/middle/family yang tidak tercetak jelas. Nama yang menyatu dengan legenda di satu box OCR dapat tetap memerlukan crop/manual review. Geometri nama dengan ukuran box yang sangat berbeda belum memiliki real-fixture coverage.
3. **Latency dan hard isolation:** p50normal masih melewati 2s, kondisi sulit dapat melewati 5s, native hard-kill10s belum tersedia. Reread adaptif menghemat waktu tetapi dapat melewatkan typo primary berconfidence tinggi; policy ini belum memiliki evaluasi holdout/kalibrasi.
4. **Lingkungan belum diuji:** optik kamera perangkat fisik, benchmark jaringan/perangkat pengguna, real heavy-load multiworker, hard native hang/worker crash/restart, GPU/ONNX/quantization, dan fault injection resource/OOM/temporary-disk produksi. Mock model-load failure tidak membuktikan pemulihan proses Paddle dari OOM.
5. **Cakupan:** sisi depan saja; tidak ada verifikasi authenticity/DMV atau benchmark PDF417. Deteksi portrait/ghost/signature merupakan candidate crops, belum benchmark detektor pada desain resmi. Identifikasi lokasi glare spesifik per-field pada foto nyata juga belum tervalidasi; quality notices saat ini advisory.
