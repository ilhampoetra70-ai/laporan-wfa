# Laporan WFA portable untuk Windows x64

Ekstrak seluruh ZIP ke folder yang dapat ditulis, lalu buka **Laporan WFA.exe**. Simpan EXE bersama folder `_internal` dan berkas pendukungnya. Python dan Node tidak perlu dipasang untuk menjalankan paket ini.

Jendela aplikasi memakai **WebView2 Evergreen** yang terpasang di Windows. Jika belum tersedia, pasang dari [situs Microsoft](https://developer.microsoft.com/microsoft-edge/webview2/), lalu buka aplikasi kembali. Windows juga memerlukan .NET Framework 4.8 atau lebih baru. Paket tidak memasang runtime secara diam-diam.

Microsoft Word desktop diperlukan untuk PDF, pratinjau, ZIP dokumen, dan Simpan seluruh dokumen. Unduhan DOCX tersedia tanpa menjalankan Word.

Tombol unduh membuka dialog **Save As** Windows. Pilih nama dan lokasi berkas, lalu simpan. Membatalkan dialog tidak membuat berkas baru. Cadangkan proyek dan Simpan salinan perubahan memakai dialog yang sama.

Paket rilis pertama menyertakan salinan `data` proyek saat dikemas, termasuk foto, paraf, dan riwayat. Data uji tidak disertakan. Arsip laporan bulanan di folder sumber tetap berada di proyek asal.

## Berkas kerja

- `data/`: laporan WFA, data Dokumen Lembur (`data/lembur/`), profil, preset, foto, paraf/TTD/logo, cadangan, dan sesi WebView2.
- `exports/`: hasil Simpan seluruh dokumen, dengan folder versi baru untuk setiap ekspor.
- `data/logs/`: petunjuk saat aplikasi atau Word gagal memproses dokumen.
- `_internal/`: komponen program; pertahankan bersama EXE.

Data berada di sebelah EXE, sehingga seluruh folder dapat dipindah bersama ke lokasi lain. Gunakan folder milik sendiri, misalnya Documents atau drive data. Aplikasi memberi pesan jika folder tidak dapat ditulis, tanpa memindahkan data otomatis ke lokasi lain.

Menutup jendela akan menyimpan perubahan yang telah diterapkan dan menghentikan server lokal milik jendela tersebut. Isian editor/profil yang belum diterapkan dipulihkan pada sesi berikutnya bila salinan sesi berhasil disimpan. Ketika simpan gagal atau ekspor/unggahan masih berjalan, tutup dibatalkan agar perubahan dapat diamankan.

Membuka EXE lagi untuk folder data yang sama mengaktifkan jendela yang sudah berjalan. Aplikasi memakai koneksi lokal `127.0.0.1`; tidak memerlukan layanan cloud. Jendela browser versi lama memakai penyimpanan sesi yang berbeda. Data yang sudah tersimpan dalam JSON dapat dipindah melalui Cadangkan proyek dan Pulihkan berkas.

## Memindah dan memperbarui

Tutup aplikasi sebelum menyalin folder. Cadangkan proyek melalui tombol Cadangkan proyek dan simpan ZIP-nya di lokasi lain.

Untuk pembaruan, ekstrak versi baru ke folder baru, salin `data` dan `exports` dari versi lama setelah aplikasi ditutup, lalu buka EXE versi baru. Pertahankan versi lama sampai data dan ekspor diperiksa. Jangan mengekstrak pembaruan dengan menimpa folder data aktif.

Ukuran paket program berbeda dari ukuran `data/webview` yang dapat bertambah karena cache browser. Arsip PDF/DOCX dari folder sumber proyek tetap menjadi arsip terpisah dan tidak diimpor sebagai kegiatan secara otomatis.

## Pemeriksaan pengembang

Build memakai `requirements-build.txt` dan lingkungan `.build/portable-env`, terpisah dari Python global. Untuk pengemasan sekali klik di Windows, jalankan `Kemaskan_Portable_WFA.bat` (memilih mode standar teruji `--standard`, uji penuh termasuk dialog UI `--full`, kemas cepat `--quick`, atau kemas ulang `--repack`). Secara manual, jalankan dari folder sumber:

```powershell
python scripts/build-portable.py
python scripts/package-portable.py --skip-checks
```

Hasil build baru selalu ditulis ke folder `.build/portable-waktu/`, dengan log, manifest SHA-256, daftar versi, dan lisensi dependency. Build tidak mengganti data pengguna atau rilis lama. Opsi `--no-install` memakai lingkungan build yang sudah disiapkan.

Pemeriksaan desktop memakai `--test-mode --hidden --cdp-port PORT` dan direktori data sementara. Port debugging tidak diaktifkan pada peluncuran normal. `--serve-only` menjalankan backend paket untuk pemeriksaan HTTP tanpa membuka jendela. Opsi teknis tersebut tidak diperlukan pengguna.

Pengujian paket memakai `node scripts/check-portable.cjs`, pemeriksaan batas unduhan memakai `python scripts/check-portable-bridge.py`, dan perbandingan halaman Word/PDF memakai `python scripts/check-frozen-exports.py`. Data pemeriksaan disimpan di folder sementara. Saat menguji dialog simpan, suite menampilkan jendela milik proses uji.
