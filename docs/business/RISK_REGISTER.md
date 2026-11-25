# Risk register

Skala likelihood/impact bersifat kualitatif untuk prioritas awal, belum hasil risk assessment formal.

| Risiko | Likelihood / impact | Pemilik | Mitigasi dan trigger |
|---|---|---|---|
| Salah label/nilai diteruskan sebagai benar | Tinggi / tinggi | AI + product | Evidence, conservative review; audit false acceptance; hentikan auto-accept bila kritis salah |
| Registry disalahartikan nationwide support | Tinggi / tinggi | Product | Status eksplisit semua 51; gate per desain dengan data berizin |
| Tidak ada dataset representatif | Tinggi / tinggi | Data owner | Consent/licensing + desain pilot; jangan klaim akurasi nasional |
| PII bocor lewat log/export/proxy/cache | Sedang / tinggi | Security | Tanpa default persistence, safe errors, no-store, review infra, akses export |
| Resource exhaustion native image/OCR | Sedang / tinggi | Backend/ops | Batas byte/pixel, concurrency/timeout; process isolation untuk produksi |
| Camera denied/browser unsupported | Sedang / sedang | Frontend | Fallback upload dan guidance; uji secure context di device |
| Perubahan Paddle API/model/dependency | Sedang / sedang | AI/ops | Pin versi, adapter tests, model cache, staged update benchmark |
| Distribusi gambar mobile beda dari synthetic | Tinggi / tinggi | ML/QA | Split kondisi capture nyata; tidak menggabung synthetic/real |
| Dokumen non-driver ID tampak serupa | Sedang / tinggi | AI/product | Unsupported/unknown; classifier heuristik belum jamin rejection |
| Operator menganggap koreksi sebagai verifikasi | Sedang / tinggi | Product/UX | Source user + batas OCR jelas, audit terpisah untuk produksi |
| Biaya review menghapus penghematan OCR | Sedang / sedang | Business | Ukur waktu dan review rate pada pilot sebelum pricing/scaling |
| Kewajiban hukum berbeda per use case | Sedang / tinggi | Legal | Review sumber data, dasar izin, DPPA bila relevan; tidak klaim compliance |

Risiko tersisa harus disetujui pemilik proses sebelum pilot dengan PII. Laporan tes lokal tidak menghapus risiko deployment, desain yang belum diukur atau kewajiban hukum.
