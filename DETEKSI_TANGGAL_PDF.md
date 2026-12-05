# Tanggal otomatis untuk Pemisah PDF WFA

Implementasi: 4 November 2026.

## Pemakaian

1. Buka ulang `Buka_Pemisah_PDF.bat`, lalu pilih PDF.
2. Biarkan **Baca tanggal otomatis saat memilih PDF** aktif. Aplikasi membaca seluruh halaman di latar belakang; tombol **Batal deteksi** menghentikan pekerjaan tanpa membuang hasil yang sudah terbaca.
3. Tanggal, bulan, tahun, dan nama file tiap bagian terisi otomatis. Label hijau menunjukkan tanggal dan halaman sumbernya. Isian tetap bisa dikoreksi manual.
4. Sesuaikan **Per Halaman** dengan isi laporan: berkas Juli–Agustus yang diuji terdiri atas dua halaman per laporan; berkas Oktober terdiri atas tiga halaman per laporan termasuk dokumentasi. Klik **Analisis / Siapkan Daftar Halaman** setelah mengubahnya. Hasil baca halaman dipakai kembali, sehingga OCR tidak diulang.
5. Periksa baris berlabel kuning. Tanggal yang berbeda dalam satu bagian menandakan pengelompokan mungkin salah. Setelah semua nama benar, gunakan **PROSES & PISAHKAN PDF**.

Tombol **Baca tanggal PDF** tersedia untuk mengulang pembacaan. Pembacaan ulang mempertahankan koreksi manual tanggal dan nama file. Perubahan **Per Halaman** membangun kembali daftar bagian dan penamaannya berdasarkan hasil baca halaman yang sudah tersedia.

## Metode

- PDF dengan lapisan teks dibaca langsung melalui PDFium.
- Jika tanggal belum ditemukan, halaman dirender sementara lalu dibaca dengan OCR bawaan Windows. Komputer ini memiliki bahasa OCR `en-US`; mesin tersebut terbukti membaca tanggal numerik dan nama bulan Indonesia pada kedua PDF uji. Tidak ada paket Python, layanan cloud, atau unggahan dokumen tambahan.
- OCR mencoba orientasi halaman yang sesuai. Untuk kolom tanggal yang sulit dibaca, aplikasi mencari posisi judul **Tanggal Pelaporan**, lalu membaca ulang gambar bagian kolom tersebut. Pemotongan gambar hanya dipakai untuk OCR; halaman PDF dan pratinjau tetap utuh.
- Tanggal dipilih dari konteks pelaksanaan/pelaporan, termasuk judul dokumentasi hasil kerja. Format numerik, nama bulan Indonesia, dan ISO didukung. Kalender diperiksa: tanggal seperti 31 Februari ditolak. NIP dan tanggal lahir tidak dijadikan tanggal WFA. Tanggal tanda tangan tanpa konteks pelaksanaan tidak langsung dipercaya.
- Tanggal yang konsisten pada halaman dalam satu bagian dipakai untuk nama hasil. Jika ada beberapa tanggal pelaksanaan yang berbeda, bagian ditandai **Periksa** dan tidak diberi tanggal tebakan.

Tanggal default berurutan dan bulan **Agustus** yang sebelumnya selalu diisi sudah dihapus. Nama berkas, bulan pada judul berkas, tanggal modifikasi berkas, dan pola hari kerja tidak dipakai untuk mengarang tanggal pelaksanaan.

## Penanganan kondisi khusus

- Nama hasil sementara menggunakan `Bagian-001-PERIKSA-TANGGAL-...pdf` sampai tanggal valid ditemukan. Pemisahan dihentikan jika nama sementara tersebut belum diselesaikan. Pengguna dapat mengisi tanggal atau menentukan nama hasil sendiri secara eksplisit.
- OCR tidak dapat memulihkan tulisan yang benar-benar hilang atau tidak terbaca pada hasil pindai. Baris semacam ini tetap memerlukan pemeriksaan manual.
- Kemampuan OCR bergantung pada paket OCR Windows yang tersedia. Kegagalan atau ketiadaan OCR ditampilkan pada status bagian; tanggal tidak diisi dengan nilai palsu.
- Deteksi tidak mengubah rotasi atau isi PDF sumber. Koreksi manual tidak ditimpa oleh hasil deteksi yang datang belakangan. Hasil pekerjaan dari PDF lama diabaikan setelah sumber diganti.
- Hasil baca halaman disimpan selama sesi aplikasi. Sumber baru dibaca ulang. Pengaturan nama/tanggal tetap mengikuti alur aplikasi desktop; tidak ada penyimpanan sesi tambahan.

## Berkas implementasi

- `pemisah_pdf_wfa.py`: kontrol deteksi, status per bagian, pengisian tanggal dan nama, koreksi manual, pembatalan, dan perlindungan nama sementara.
- `pdf_wfa_dates.py`: pembacaan teks, parsing tanggal, pemilihan bukti per bagian, OCR lokal, dan pembacaan kolom tanggal.
- `scripts/ocr-pdf-pages.ps1`: worker OCR Windows dengan protokol JSON lokal. Gambar dibaca ke memori agar WinRT tidak mengunci berkas sementara.
- `scripts/check-pdf-dates.py`: parser, PDF berlapis teks, OCR dokumen nyata, interaksi Tkinter, dan hasil pemisahan.

## Bukti pengujian

Hasil akhir: **96 pemeriksaan tanggal**, **135 pemeriksaan rotasi/pemisahan**, dan **202 pemeriksaan keutuhan gambar/halaman** lulus.

`scripts/check-pdf-dates.py` menguji seluruh 20 halaman PDF Juli–Agustus dan 27 halaman PDF Oktober, dengan hasil 19 tanggal laporan:

- Agustus 2026: 04, 07, 11, 14, 18, 21, 28.
- Juli 2026: 24, 28, 31.
- Oktober 2026: 02, 06, 09, 13, 16, 20, 23, 27, 30.

Sembilan PDF Oktober benar-benar dipisahkan dalam folder uji; masing-masing berisi tiga halaman, nama tanggal/bulan benar, dan rotasi 270° tetap diterapkan. Hash sumber diperiksa sebelum/sesudah. Uji juga mencakup teks PDF tanpa OCR, tanggal ambigu/tidak valid, pemilihan tanggal pelaporan dibanding tanggal tanda tangan, koreksi manual, nama kustom, cache saat pengelompokan berubah, pembatalan, hasil terlambat, serta deteksi otomatis saat memilih PDF.

Jalankan:

```powershell
rtk proxy python scripts/check-pdf-dates.py
rtk proxy python scripts/check-pdf-rotation.py
rtk proxy python scripts/check-pdf-rotation-fit.py
```

Bukti tanggal: `.impeccable/review/pdf-date-detection/checks.json`, `october-desktop.png`, `october-minimum.png`, dan folder `october-split`. Berkas produksi tidak diganti oleh uji. Cadangan aplikasi sebelum fitur ini: `backups/sebelum-deteksi-tanggal-pdf-20261104-102547`.

Rujukan API: [PDFium extraction/rendering](https://pypdfium2.readthedocs.io/en/stable/python_api.html) melalui Context7; [Microsoft Windows OCR](https://learn.microsoft.com/en-us/uwp/api/windows.media.ocr.ocrengine.recognizeasync) untuk pengenalan bitmap lokal. Dukungan dan perilaku OCR diverifikasi langsung pada komputer ini.
