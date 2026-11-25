# Acceptance criteria dan release gates

Gate lokal fungsional memerlukan upload/camera implementation, secure decode, real OCR dijalankan pada environment yang didukung, hasil berbukti dan unknown/missing jujur, manual correction revalidation, JSON export, error flow, backend/frontend running/build serta tes otomatis yang tersedia. Bukti yang menggunakan fake engine harus dilabeli integration test, bukan inference.

Gate pilot memerlukan dataset berizin dan anotasi, daftar desain didukung, target risk/accuracy yang disepakati, false acceptance dan review rate terukur, perangkat/camera/mobile yang diuji, TLS, operator authentication, key/role policy, privacy review dan batas kapasitas. Proposed critical-field target 99% pada supported high-quality layouts tidak otomatis terpenuhi oleh angka rata-rata.

Gate produksi memerlukan independent security review, dependency/model-license review, penanganan incident/retensi/rollback, observability tanpa PII, isolasi resource, review legal yang sesuai penggunaan dan benchmark per desain yang representatif. Semua gap high risk harus dimitigasi atau diterima pemilik berwenang.

Jumlah state registry=51 tidak memenuhi gate pilot atau produksi. Null accuracy dengan nol authorized samples adalah hasil yang benar. Koreksi manusia meningkatkan kegunaan sesi, tetapi tidak boleh dihitung sebagai akurasi model.
