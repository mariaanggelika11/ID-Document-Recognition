# Business rules

| ID | Aturan | Jenis |
|---|---|---|
| BR01 | Nilai tanpa evidence tidak boleh diciptakan; unknown tetap null | Ekstraksi |
| BR02 | License number tetap string, termasuk leading zero | Format |
| BR03 | Tanggal ambigu/tidak ada tanggal kalender valid tidak dipaksa menjadi ISO | Format |
| BR04 | DOB masa depan/tidak masuk akal serta issue/expiry yang tidak konsisten memerlukan review | Konsistensi |
| BR05 | Missing license number, first/last name, DOB, expiry atau issuing state memerlukan review | Review |
| BR06 | State pada alamat tidak otomatis issuing state; kandidat bersaing dapat tetap unresolved | Klasifikasi |
| BR07 | Confidence kebenaran null sampai dikalibrasi; skor OCR/asosiasi bukan probabilitas benar | Skor |
| BR08 | Optional attribute absen tidak diisi dari foto, nama atau asumsi negara bagian | Privasi/ekstraksi |
| BR09 | Koreksi mempertahankan raw evidence dan memberi source user; bukan verifikasi otoritatif | Provenance |
| BR10 | OCR tidak memvalidasi keaslian, identitas, status aktif maupun database DMV | Batas produk |
| BR11 | REAL ID visual indicator tidak membuktikan keaslian; tanpa detector tervalidasi tetap null | Batas visual |
| BR12 | Registry state tidak sama dengan dukungan desain; generasi lama tidak otomatis invalid | Cakupan |
| BR13 | Dokumen non-driver ID, barcode/back, passport dan mDL di luar scope | Scope |
| BR14 | Raw gambar dan hasil tidak dipersist secara default; ekspor adalah tindakan pengguna | Retensi |
| BR15 | Aturan identifier khusus state hanya boleh ditambahkan dengan sumber terverifikasi dan tes | Profil |

Tidak ada external authoritative validation yang diimplementasikan. Validasi format atau konsistensi hanya mendeteksi sebagian kesalahan transkripsi. Ambang kualitas dan review harus disetel menggunakan data berizin; jangan menurunkannya agar demo terlihat lebih berhasil.
