# Aplikasi Android Clearline

Implementasi 29 November 2026 memakai Capacitor 8.6.3, React 19, TypeScript dan Vite. Source UI dipakai bersama dengan `frontend/`; hasil build masuk ke `mobile/dist` dan dibundel dalam APK. Aplikasi tidak memuat halaman aplikasi dari `server.url` pada WebView. Python dan model PaddleOCR tetap berada di server.

## Build dan jalankan

Pasang Node 24, JDK 21, dan Android Studio dengan SDK 36/build tools 36. Perangkat minimal Android 7/API 24, dengan Android System WebView yang diperbarui. Launcher mendeteksi SDK dan JDK pada lokasi umum macOS. Untuk lokasi lain, set `ANDROID_HOME` ke SDK dan `JAVA_HOME` ke JDK 21.

Jalankan dari root proyek:

```sh
npm run android
```

Pilih emulator atau HP yang terdeteksi. HP memerlukan USB debugging dan persetujuan koneksi pada perangkat. Script memasang dependensi mobile jika belum ada, membangun UI, menyinkronkan Capacitor, lalu memasang dan menjalankan aplikasi. Build pertama memerlukan internet untuk dependensi npm/Gradle.

| Perintah | Hasil |
| --- | --- |
| `npm run android:apk` | Membuat `artifacts/android/Clearline-debug.apk` |
| `npm run android:open` | Menyinkronkan dan membuka `mobile/android` di Android Studio |
| `npm run android:sync` | Membangun UI dan menyinkronkan project native |

APK tersebut adalah build pengujian dengan debug key, bukan artefak release untuk Play Store. Signing release, penyimpanan signing key, dan distribusi perlu disiapkan terpisah; key dan APK tidak masuk Git.

## Koneksi dan alur pengguna

Server default adalah `https://scandriverlicense.bulmar.tech`; ubah melalui tombol **Server** di aplikasi. Perubahan server menghapus foto dan hasil aktif. Untuk default build lain, salin `mobile/.env.example` menjadi `mobile/.env.local` dan atur `VITE_CLEARLINE_SERVER_URL` sebelum build. Variabel `VITE_*` bersifat publik: jangan isi dengan secret.

Permintaan API memakai transport HTTPS native Capacitor menuju gateway Clearline yang sudah ada. CORS browser tidak membatasi transport ini; perubahan CORS atau deployment backend tidak diperlukan untuk implementasi Android ini. API key OCR tetap di server dan tidak dibundel dalam APK. Redirect API ditolak; URL server harus HTTPS.

1. Pilih **Upload a photo** atau **Take a photo**.
2. Periksa preview; gunakan crop/rotate bila diperlukan.
3. Tekan **Analyze document**, lalu periksa atau koreksi hasil.
4. Salin JSON atau gunakan menu native untuk menyimpan/berbagi file.

Memilih, mengambil, atau memulihkan foto tidak otomatis menjalankan OCR. Batas koneksi dan baca transport native masing-masing 15 detik. Cancel segera menghentikan penantian UI dan mengabaikan respons terlambat; penghentian request native atau proses OCR yang sudah dimulai di server tidak dijamin.

## Kamera, lifecycle, dan privasi

Plugin Camera dipin pada 8.2.7 dan memakai `getPhoto`, karena jalur ini menyimpan pending camera call ketika Android mematikan proses aplikasi saat kamera sistem terbuka. Jalur API baru `takePhoto` pada versi tersebut belum menyimpan state yang sama. Listener `appRestoredResult` memulihkan preview; tombol Back menutup dialog aktif atau meminimalkan aplikasi.

Capture memakai kualitas JPEG 100, koreksi orientasi, tanpa batas width/height tambahan, tanpa editor native, dan tanpa menyimpan foto ke galeri. Tidak ada izin CAMERA atau storage tambahan pada manifest aplikasi; kamera dibuka melalui intent sistem. Salinan sementara milik aplikasi dibersihkan pada `finally` setelah dibaca ke memori, termasuk file kamera di direktori Pictures milik aplikasi. File galeri pengguna tidak dihapus. Pembersihan tidak dijalankan saat startup sebelum pending capture dipulihkan.

Ekspor untuk native Share berada di private cache aplikasi. File ekspor berumur lebih dari 24 jam dibersihkan pada peluncuran berikutnya; cache dapat bertahan selama itu. Backup cloud dan device transfer dinonaktifkan. Cleartext HTTP ditolak. Build release mematikan WebView debugging dan memakai `FLAG_SECURE` untuk melindungi preview dari screenshot/recents. Build debug mengizinkan inspeksi dan screenshot untuk pengujian.

## Verifikasi dan batas bukti

Build debug dan pengujian emulator telah berhasil. Pada uji kamera, proses aplikasi dimatikan saat kamera terbuka; setelah kembali, preview 1440×1920 berhasil dipulihkan tanpa auto OCR. Pemeriksaan filesystem memastikan file capture sudah dibersihkan. Pemilih foto native juga berhasil membuka contoh buatan 1600×1000 dan menjalankan OCR; kelima field utama yang dianotasi sesuai, dengan satu pengukuran 4,947 detik. Pengukuran upload UI awal adalah 7,162 detik pada satu contoh. Angka tersebut bukan benchmark latensi atau akurasi umum.

Review bertanda tangan melalui transport native ke server HTTPS berhasil menerima koreksi `first_name`; JSON ekspor tidak memuat token review. File JSON native terverifikasi valid dan menu berbagi Android berhasil terbuka. Tujuh pengujian transport native dan 48 pengujian browser unik lulus, beserta lint, typecheck, dan build web. Android Lint dan build APK juga berhasil. Belum ada klaim pengujian HP fisik, distribusi Play Store, atau keberhasilan seluruh foto/state. Foto, prediksi, dan bukti yang memuat data privat tetap di lokasi yang diabaikan Git.

Untuk pemeriksaan source mobile:

```sh
npm --prefix mobile test
npm --prefix mobile run build
```

Rujukan resmi: [konfigurasi Capacitor](https://capacitorjs.com/docs/config), [Camera dan pemulihan activity](https://capacitorjs.com/docs/apis/camera), [backup Android](https://developer.android.com/identity/data/autobackup).
