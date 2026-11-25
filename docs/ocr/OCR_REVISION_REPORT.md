# Laporan revisi OCR end to end

Tanggal: 24 November 2026. Masalah yang diperbaiki adalah teks terbaca tetapi gagal dipetakan, dipilih atau dinormalisasi menjadi field. UI dua kolom dipertahankan.

## A. Root cause

Lima kegagalan terkonfirmasi: alias belum lengkap, label OCR parsial, pemilihan tetangga tanpa validasi tipe yang cukup, syarat bbox bawah yang terlalu ketat, dan tanggal ambigu dibuang tanpa konteks dokumen AS. Pencocokan NAME di dalam street juga menciptakan full_name yang salah. [Analisis lengkap](OCR_ROOT_CAUSE_ANALYSIS.md) menelusuri upload sampai rendering dengan bukti sebelum/sesudah.

## B. Code changes

- `backend/app/extraction/{tokens,labels,candidates,spatial}.py`: grouping kata/baris, label toleran OCR, validator kandidat, ranking dan trace alasan diterima/ditolak.
- `backend/profiles/generic/front-v1.yaml`: vocabulary generik versi 2; tetap tanpa koordinat/desain negara bagian.
- `backend/app/validation/{dates,rules}.py` dan `schemas/models.py`: given_names, konteks tanggal, normalisasi height, per-field bbox/method/provenance dan metadata evidence.
- `backend/app/preprocessing/images.py`: original pixels tetap tersedia dalam memori, dimensi/transform/boundary dan inverse mapping eksplisit.
- `backend/app/ocr/refinement.py`: maksimal dua reread crop atribut pendek berkeyakinan rendah; tidak mengganti lookalike secara deterministik.
- `backend/app/services/{recognition,diagnostics}.py`, config dan main API: perakitan field/normalisasi, diagnostics opt-in berautentikasi dan nonaktif di production.
- Frontend workspace, fields dan preview: auto-scan default, dedupe SHA-256, abort/stale guard, given names, raw evidence, hitungan OCR/field/critical yang terpisah, serta panel developer terbatas.

## C. OCR engine

Tetap memakai PaddleOCR 3.7.0, PaddleX 3.7.2 dan Paddle 3.0.0 CPU, dengan bobot yang sama. API predict dan hasil token/polygon/skor diverifikasi pada environment terpasang. Tidak ada external LLM/VLM, SDK MiniAiLive, engine mock pada inferensi nyata, atau output statis dari contoh.

## D. Extraction improvements

Customer identifier dikenali sebagai license_number, hyphen/prefix/leading zero dipertahankan, dan serial dekoratif/DL header tidak digunakan sebagai class. Family name dan Given names diasosiasikan terpisah; JOHN DOE tidak dipisah menjadi first/middle secara asumtif. Tiga tanggal dipilih berdasarkan label dan geometri, bukan urutan kemunculan. Spasi state/ZIP yang hilang dan fragmen street tambahan dipulihkan dari token berdekatan. Height/weight/sex mempunyai validator tipe; bbox overlap kecil tidak lagi membuang value yang benar.

Semua nilai tetap dapat ditelusuri melalui evidence IDs dan bbox asli. Normalized bbox secara eksplisit berada dalam processed-document space. Transform/inverse dan mapping source-frame diuji. Missing/unreliable data tetap null atau needs_review.

## E. Hasil file Maryland yang sama

| Field | Sebelum, hasil eksekusi lama | Sesudah, hasil OCR nyata |
|---|---|---|
| License number | null | MD-12345678901 |
| DOB | null | 1990-05-25 |
| Issue date | null | 2025-10-01 |
| Expiration | null; raw 10/01/2033 dibuang | 2033-10-01 |
| Last name | SAMPLE | SAMPLE |
| Given names | field belum didukung | JOHN DOE |
| First / middle name | null | null, tidak ditebak |
| Street | 123 LONG EXAMPLE NAME ST | 123 LONG EXAMPLE NAME ST 1000 |
| City / address state / ZIP | null | ANYTOWN / MD / 20650 |
| Sex | null | M |
| Height | M, salah | 5'10"; raw 5-10" dipertahankan |
| Weight | null | 180 |
| Full name | ST, salah | null, tidak dicetak sebagai field tersendiri |
| Endorsements | Date of issue, salah | null |

**5 → 14 field terisi**. Ketiga tanggal dan identifier berasal dari piksel contoh yang sama. Label DOB/Sex parsial masih menyebabkan review flag; value tidak lagi kosong. Restrictions pada sumber asli belum terbaca andal dan tetap null. Class B hanya terisi karena label Classifications dan B benar-benar terbaca pada file asli; DL tidak dianggap license class.

## F. Testing evidence

Backend: **124 tests passed**; frontend: **14 browser tests passed**; evaluator: **9 tests**, termasuk given_names sebagai alternatif slot nama kritis tanpa memberi kredit pada first_name null. Total **147 automated tests**. Typecheck, ESLint, Ruff dan OpenAPI check lulus. Perintah utama:

```sh
.venv/bin/python -m pytest -c backend/pyproject.toml backend/tests -q
.venv/bin/python -m ruff check backend/app backend/tests backend/scripts
.venv/bin/python backend/scripts/export_openapi.py --check
npm --prefix frontend run typecheck
npm --prefix frontend run lint
npm --prefix frontend run build
PLAYWRIGHT_CHROMIUM_EXECUTABLE='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' npm --prefix frontend run test:e2e
```

Actual image inference, tanpa mock:

```sh
.venv/bin/python backend/scripts/check_ocr_regression.py --maryland-example '/path/to/the/supplied-example.webp' --report /private/tmp/ocr-regression-summary.json
```

Lulus: authored Maryland **18/18**, authored Texas **16/16**, sumber Maryland pengguna **15/15** annotated fields. Angka ini exact-match assertion pada contoh terbatas, termasuk null first/middle; untuk sumber asli, nilai terlihat yang diuji adalah **13/13**. Tidak boleh disebut akurasi negara bagian. Fail awal (T→1 pada OCR dan SexF tergabung) diperbaiki melalui OCR crop nyata dan pemisahan label bertipe. Ekspektasi height dinyatakan dalam format canonical tanpa zero padding; raw tetap tidak berubah.

Browser suite membedakan mock kontrak, request proxy nyata, dan browser nyata tanpa mock. Bukti alur source-image → auto OCR → field population → review → download JSON terdapat di [laporan browser](before-after/live-browser-maryland.json). Screenshot hanya memakai [fixture buatan](maryland-revision-workspace.png), tanpa menyalin portrait gambar pengguna.

Suite14 juga diulang pada server baru port3002 dengan konfigurasi CI mandiri dan key non-rahasia khusus test: **14 passed (4,1 s)**. Ini eksekusi lokal dengan CI-mode, bukan klaim hosted GitHub Actions sudah berjalan. Satu assertion browser awal sempat memakai nilai Restrictions T dari fixture buatan untuk foto sumber; anotasi kedua sumber dipisahkan, dan keterbatasan Restrictions null pada foto asli tetap dicatat, bukan diisi paksa.

Versi revisi telah diaktifkan pada alamat utama localhost:3000, menggantikan proses lama setelah pengujian terpisah. [Verifikasi alamat utama](before-after/local-primary-verification.json) membaca 35 token/14 field dan memverifikasi 15 anotasi pada source yang sama; auto-scan tersedia dan diagnostics nonaktif secara default. Satu pengukuran request sekitar 3,37 detik tidak merupakan SLA.

Diagnostics memerlukan `APP_ENV=development`, `OCR_DIAGNOSTICS_ENABLED=true`, service key, serta opt-in multipart `diagnostics=true`. Default tidak mengandung trace sensitif. Production tetap menolak request diagnostik meskipun flag diaktifkan. UI tidak menyimpan data ke localStorage. Raw diagnostic source response disimpan hanya dalam direktori sementara berizin terbatas selama pengujian.

## G. US coverage

Registry tetap 51 yurisdiksi. Yang diuji pada revisi ini adalah satu contoh fiktif Maryland yang diberikan pengguna dan dua specimen yang dibuat sendiri, bukan dataset desain resmi atau kartu asli berizin yang representatif. Tidak ada koordinat negara bagian, verified layout, DMV check atau klaim akurasi nationwide yang ditambahkan. Parser generik bekerja dengan label/geometri dan menerima profil layout versi lain pada arsitektur yang sudah ada.

## H. Next steps

Prioritas selanjutnya: dataset berizin per desain/generasi dan mobile capture; ukur false acceptance serta review rate; kalibrasi score/review threshold; evaluasi orientation/layout model hanya bila held-out benchmark menunjukkan keuntungan. Docker/Linux, GPU, physical camera, load test dan pentest tetap belum dinyatakan terverifikasi. OCR tidak membuktikan keaslian identitas.
