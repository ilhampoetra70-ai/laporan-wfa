# Rilis portable WFA, 7 November 2026

Paket desktop Windows x64 sudah dibuat dan diuji dari ZIP hasil distribusi. Buka `dist/Laporan-WFA-Portable-20261107-211509/Laporan WFA.exe`, atau ekstrak ZIP dengan nama folder yang sama ke lokasi lain. Pertahankan EXE bersama `_internal` dan berkas pendukungnya.

## Ukuran hasil pengukuran

| Isi | Byte | MB desimal |
|---|---:|---:|
| Program dan panduan | 54.241.621 | 54,24 |
| Salinan data proyek | 2.038.819 | 2,04 |
| Folder rilis lengkap, termasuk metadata | 56.283.263 | 56,28 |
| ZIP distribusi | 30.224.004 | 30,22 |

Estimasi awal 100 MB ternyata lebih besar dari hasil build ini. Sebagian besar ukuran tetap berasal dari komponen yang menjalankan Python, membaca gambar, menyusun Word, dan merender PDF. Berkas besar di antaranya codec AVIF 7,89 MB, PDFium 7,26 MB, EXE 6,87 MB, runtime Python 6,77 MB, OpenSSL crypto 5,23 MB, dan parser XML `etree` 4,09 MB. Angka tersebut adalah bagian dari total program, bukan tambahan di luar total.

Build memakai lingkungan Python khusus. Dependency global seperti PySide6 tidak ikut terbawa. Codec gambar dan fungsi laporan dipertahankan. WebView2 Evergreen memakai runtime Windows yang sudah terpasang; paket tidak menyertakan browser lengkap. Cache sesi di `data/webview` baru dibuat saat aplikasi dipakai dan dapat menambah ukuran folder setelah peluncuran.

## Perilaku aplikasi

Jendela desktop menjalankan antarmuka web yang sama. Server hanya memakai `127.0.0.1`, berjalan bersama jendela, lalu berhenti setelah jendela berhasil ditutup. Peluncuran kedua untuk data yang sama mengaktifkan jendela pertama.

Laporan, profil, foto, paraf, dan riwayat berada di `data` di sebelah EXE. Hasil Simpan seluruh dokumen berada di `exports`. Pemindahan dilakukan dengan menyalin seluruh folder ketika aplikasi sudah ditutup. Unduhan laporan, cadangan proyek, dan JSON pemulihan membuka dialog simpan Windows. Berkas baru ditulis ke lokasi tujuan setelah seluruh hasil berhasil diperoleh.

Tutup jendela menyelesaikan penyimpanan perubahan yang sudah diterapkan. Draf editor dan profil dipulihkan dari sesi WebView2 pada pembukaan berikutnya bila salinan sesi tersimpan. Tutup dibatalkan selama ekspor, render Word, unggahan, atau penyimpanan belum aman.

## Bukti pengujian

| Pemeriksaan | Hasil |
|---|---|
| Backend dan penyimpanan proyek | 11 uji lulus |
| Launcher web dan penguncian data | 4 skenario lulus |
| Unduhan native, pembatalan, batas endpoint, kegagalan, koneksi terputus | 5 uji lulus |
| Regresi antarmuka browser | 40 pemeriksaan lulus |
| EXE dengan PATH berisi komponen Windows saja | 21 pemeriksaan lulus |
| ZIP final diekstrak dan dijalankan ulang | 7 pemeriksaan lulus |
| Word/PDF/pratinjau: normal, foto, teks panjang, paraf | 4 kasus, selisih piksel 0 |

Empat kasus ekspor masing-masing menghasilkan 2, 3, 8, dan 4 halaman. DOCX dirender ulang melalui Word untuk dibandingkan dengan PDF dan gambar pratinjau. Kasus teks panjang juga memeriksa dokumen per kegiatan dalam ZIP. Paraf tetap proporsional dengan tinggi maksimal 1,5 inci dan berada di kolom tanda tangan.

ZIP final berhasil membuka laporan asli November 2026 beserta foto dan paraf. Laporan lengkap tersebut menghasilkan 16 halaman. Tombol cadangan dan JSON pemulihan berhasil menyimpan berkas melalui dialog Windows. Percobaan menutup jendela saat Word sungguhan memproses laporan ditolak; setelah selesai, penutupan normal menghentikan server.

Pemeriksaan EXE memakai salinan sementara dalam path yang mengandung spasi dan karakter Unicode. PATH proses aplikasi tidak menyediakan Python atau Node. Pemeriksaan berjalan pada laptop ini dengan Evergreen 156.0.4314.58; ini belum menjadi pengujian di seluruh versi Windows atau perangkat lain. Microsoft Word desktop tetap diperlukan untuk render PDF dan pratinjau. DOCX dapat dibuat tanpa menjalankan Word.

Hasil rinci berada di `.impeccable/review/portable/release.json` dan `release-checks.json`. Rujukan artefak antarmuka dan ekspor dicatat dalam berkas tersebut. `manifest.json` di folder rilis memuat checksum komponen program; `release-info.json` merekam checksum salinan data saat dikemas.

## Data dan pemulihan

Rilis menyalin data yang sudah tersimpan di proyek: periode November 2026, profil, seluruh foto/paraf, dan riwayat migrasi. Arsip PDF/DOCX bulanan tetap berada di folder sumber. Berkas log, kunci proses, cache browser, lingkungan build, dan data pengujian tidak masuk ZIP rilis.

Cadangan sebelum pekerjaan ini berada di `backups/sebelum-portable-20261107-204544`. Pemeriksaan SHA-256 terhadap 99 berkas data dan arsip asli tidak menemukan perubahan. Kandidat awal dalam `.build` yang sempat dibuka pengguna tidak diganti atau dihentikan. Gunakan folder `dist` untuk rilis final; cara pembaruan dijelaskan dalam `PORTABLE.md`.

SHA-256 ZIP final:

```text
bbd2e5aa938610f1a80c58b0ae24f67b8f3fb42a271f92f86779f9eeedd30b3f
```
