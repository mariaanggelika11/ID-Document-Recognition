# Scope dan asumsi

MVP memproses **front physical US Driver's License** satu gambar per request. Target arsitektur adalah 50 states dan D.C. dengan beberapa generasi/layout, tetapi registry bukan bukti keberhasilan pembacaan. Tidak ada dataset nyata berizin yang disediakan saat baseline ini dibuat. Generic profile berfungsi sebagai mekanisme ekstraksi berlabel, bukan klaim desain resmi.

MUST HAVE mencakup upload/camera, validasi, OCR asli, field schema, provenance, correction, JSON, API, keamanan dasar dan evaluasi. SHOULD HAVE mencakup profil pilot berbukti, analisis operator dan penguatan worker/auth. COULD HAVE mencakup model layout/VLM lokal, GPU, SDK dan multi-tenant. OUT OF SCOPE mencakup barcode belakang, dokumen negara lain/non-driver ID, face matching/liveness, fraud, DMV, pembayaran dan verifikasi identitas.

Asumsi operasional: operator berwenang memproses dokumen, host OCR dikendalikan organisasi, kamera tersedia pada secure context, model open-source dapat dipasang pada lingkungan yang didukung, dan API tidak terekspos publik tanpa lapisan akses. Tidak ada asumsi bahwa user dapat mengunggah dokumen pihak lain tanpa izin.

Dependency yang memblokir klaim lebih luas: sampel berizin per desain, anotasi independen, spesifikasi hardware, penetapan risiko field, review lisensi model beserta dependensinya, threat assessment, dan keputusan legal sesuai penggunaan. Bila dependency absen, deliverable tetap berupa implementasi/test lokal dan daftar gap; status produksi tetap belum tervalidasi.
