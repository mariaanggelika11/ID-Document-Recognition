# Clearline Android

Aplikasi Android memakai UI React Clearline yang dibundel lokal melalui Vite dan Capacitor 8. Kamera, pemilih foto, clipboard, serta berbagi file memakai plugin native. OCR tetap berjalan di server, setelah pengguna menekan **Analyze document**.

## Jalankan dari root proyek

Prasyarat: Node 24, JDK 21, Android Studio dengan SDK 36. Emulator atau HP memerlukan Android 7/API 24 ke atas dan Android System WebView yang diperbarui. Script mencari SDK/JDK otomatis pada lokasi umum macOS; gunakan `ANDROID_HOME` dan `JAVA_HOME` bila berada di lokasi lain.

```sh
npm run android
```

Pilih emulator atau perangkat yang ditampilkan. Untuk HP, aktifkan USB debugging dan izinkan komputer pada perangkat.

```sh
npm run android:apk
```

APK pengujian dibuat di `artifacts/android/Clearline-debug.apk`. APK ini ditandatangani dengan debug key; distribusi release memerlukan signing key terpisah.

```sh
npm run android:open
```

Perintah terakhir membuka project native di Android Studio. Dependensi mobile dipasang otomatis bila belum tersedia; build pertama memerlukan internet.

## Gunakan

Server default: `https://scandriverlicense.bulmar.tech`. Tombol **Server** dapat menggantinya dengan URL HTTPS lain. Tidak ada API key OCR di APK. Ambil/pilih foto, periksa preview, lalu tekan **Analyze document**. Mengambil foto tidak otomatis menjalankan OCR.

Lihat [panduan Android](../docs/operations/ANDROID_APP.md) untuk arsitektur, privasi, pengujian, dan batasan release.
