# Analisis ukuran portable WFA

Pemeriksaan 7 November 2026. Status: analisis, belum mengemas aplikasi dan belum menghapus komponen. Semua ukuran memakai MB desimal, yaitu 1.000.000 byte.

Estimasi sebelumnya 80–120 MB adalah perkiraan konservatif, bukan ukuran folder hasil build. Pengukuran ini mempersempit kandidat yang perlu dibawa. **Target awal yang layak diuji adalah 45–65 MB setelah diekstrak**, dengan antarmuka WebView2 Evergreen dan fungsi laporan tetap tersedia. Angka tersebut merupakan target rekayasa; belum dapat dipastikan sebelum build dan pemeriksaan isinya. Runtime Evergreen, runtime .NET sistem, Microsoft Word, data pengguna, serta cache yang tumbuh saat dipakai tidak termasuk target itu.

## Komponen yang terukur

Ukuran library berikut berasal dari instalasi Python 3.14.4 di laptop ini, tanpa `__pycache__`. Angkanya bukan ukuran otomatis yang akan dikumpulkan packager.

| Komponen | Ukuran | Peran |
|---|---:|---|
| Kode server, generator, penyimpanan, script Word, web, dan logo | 0,645 MB | Logika aplikasi dan tampilan |
| Pillow | 14,573 MB | Validasi, orientasi, ubah ukuran, konversi foto, dan kanvas paraf |
| lxml | 9,011 MB | XML untuk python-docx |
| python-docx | 1,538 MB | Membuat DOCX yang dapat diedit tanpa menjalankan Word |
| pypdfium2 dan komponen raw | 7,575 MB | Pratinjau, hitung halaman, teks aksesibel, dan pemisahan PDF per tanggal |
| `python314.dll` | 6,767 MB | Interpreter Python |
| Data aplikasi saat pemeriksaan | 2,040 MB | Data/aset pengguna; dipisahkan dari paket program |

Interpreter juga membutuhkan modul standar dan sejumlah DLL. Seluruh kode sumber standar yang disaring dari test/Tk/IDLE/ensurepip sekitar 10,77 MB, sedangkan seluruh berkas DLL/PYD di folder DLLs tanpa Tcl/Tk sekitar 11,93 MB. **Kedua angka itu bukan daftar kebutuhan final:** build normal dapat membawa subset modul dan mengarsipkan bytecode. Karena itu angka instalasi tidak dijumlahkan begitu saja menjadi ukuran portable.

## Prioritas pemangkasan tanpa mengurangi fungsi pengguna

| Prioritas | Kandidat | Besar yang terukur | Tindakan dan batasnya |
|---|---|---:|---|
| 1 | Codec AVIF Pillow | 7,893 MB | Kecualikan `PIL.AvifImagePlugin` dan `_avif`. API unggahan hanya menerima JPEG, PNG, dan WebP; tidak ada janji dukungan AVIF yang perlu dipertahankan. |
| 2 | FreeType dan color management Pillow | 2,433 MB | `_imagingft` 2,163 MB dan `_imagingcms` 0,270 MB adalah kandidat eksklusi. Aplikasi tidak menggambar teks melalui Pillow atau menggunakan ImageCms; teks resmi dirender Word. Verifikasi ulang setiap jalur gambar setelah build. |
| 3 | Modul lxml di luar etree | 2,580 MB binary opsional | Aplikasi/python-docx mengimpor `lxml.etree`; `objectify`, helper HTML, `sax`, dan `builder` merupakan kandidat yang tidak dibawa. Tetap pertahankan etree dan kebutuhan internalnya. Ukuran header, Cython source, atau modul yang sudah otomatis tidak dikumpulkan packager tidak dihitung lagi sebagai penghematan. |
| 4 | Tkinter/Tcl/Tk | Sekitar 9,2 MB untuk folder Tcl dan DLL, belum termasuk seluruh wrapper | Web laporan tidak memakai Tkinter. Utilitas `pemisah_pdf_wfa.py` adalah alat terpisah dan jangan dijadikan entry point build web. Penghematan ini berlaku hanya jika dependensi Tk memang masuk build awal. |
| 5 | Berkas pengembangan | Terpisah dari paket program | Bawa hanya kebutuhan runtime. Dari folder scripts, web laporan memerlukan `word-export.ps1`; test browser, PDF fixture, screenshot, Node/Playwright, dan alat diagnosis tidak diperlukan pengguna aplikasi. |

PyInstaller memiliki hook Pillow yang mengumpulkan semua modul image plugin. Jadi codec gambar yang tidak dipakai perlu diperiksa secara sengaja, bukan diasumsikan hilang otomatis. Daftar plugin pendukung juga perlu dipertahankan dengan benar: **jangan menghapus TiffImagePlugin/TiffTags hanya karena unggahan TIFF tidak ditawarkan**, karena JPEG/EXIF dapat memakainya secara internal. Sumber: [hook resmi Pillow pada PyInstaller](https://github.com/pyinstaller/pyinstaller/blob/develop/PyInstaller/hooks/hook-PIL.Image.py), [fitur library eksternal Pillow](https://pillow.readthedocs.io/en/stable/installation/building-from-source.html).

Perkiraan sekitar 10,3 MB untuk tiga binary Pillow adalah kandidat paling langsung. Angka lxml dan Tk bersyarat pada isi build. **Seluruh potensi di tabel tidak boleh dijumlahkan sebagai pengurangan pasti dari estimasi 80–120 MB**, karena belum ada build pembanding dan beberapa modul mungkin sudah tidak dikumpulkan secara default.

## Hindari dependensi global yang ikut terkemas

Instalasi Python global di laptop ini memuat:

| Library | Ukuran terpasang tanpa cache | Hubungan dengan aplikasi |
|---|---:|---|
| PySide6 | 662,689 MB | Tidak dipakai web laporan. Qt6WebEngineCore.dll sendiri 203,449 MB. |
| shiboken6 | 3,095 MB | Pendukung PySide6; tidak diperlukan bila memakai backend EdgeChromium melalui WinForms. |
| NumPy | 20,612 MB | Tidak dipakai alur laporan. |
| `numpy.libs` | 21,164 MB | Binary pendukung NumPy; tidak diperlukan alur laporan. |

Angka ini **bukan ukuran aplikasi kita** dan bukan komponen yang sudah termasuk dalam estimasi portable sebelumnya. Risiko muncul bila build mengambil dependensi opsional dari lingkungan global. pywebview sendiri mengingatkan bahwa backend Qt yang terpasang bisa ikut dikumpulkan meskipun aplikasi memakai renderer lain. Gunakan virtual environment khusus build dengan kebutuhan produksi saja, pilih EdgeChromium secara eksplisit, dan kecualikan renderer alternatif yang tidak dipakai. Sumber: [panduan freezing pywebview](https://github.com/r0x0r/pywebview/blob/master/docs/guide/freezing.md).

`pypdfium2` juga menyediakan jalur NumPy secara opsional. Alur kita memakai `bitmap.to_pil()`, bukan `to_numpy()`; sumber lokal `pypdfium2/_lazy.py` menunjukkan impor NumPy terpisah. Lingkungan bersih dan eksklusi NumPy mencegah dependensi ini masuk tanpa kebutuhan.

## Berkas proyek yang bukan isi paket program

- `.impeccable`: sekitar 39,66 MB bukti uji dan artefak pengembangan.
- `backups`: sekitar 3,61 MB cadangan saat ini.
- Folder sumber Juli, Agustus, September, dan Oktober: sekitar 20,59 MB, belum menghitung dokumen lain di root proyek.
- Node, Playwright, `pdfplumber`, serta script pengujian digunakan untuk pengembangan/verifikasi.

Berkas-berkas tersebut tetap dipertahankan di proyek/arsip. Paket program baru menggunakan daftar berkas yang diizinkan; data dan laporan lama dapat dibawa sebagai arsip terpisah. Ini mencegah kemasan berlebihan, bukan alasan menghapus data pengguna. Estimasi portable sebelumnya juga tidak bermaksud memasukkan seluruh folder proyek tersebut.

## Komponen yang sebaiknya tetap dibawa

1. **PDFium, terutama `pdfium.dll` sekitar 7,26 MB.** `report_export.py` menggunakannya untuk hitung/render halaman, pengambilan teks, dan pemisahan PDF dari dokumen gabungan. Menghapusnya memerlukan perubahan beberapa alur serta pembuktian kesamaan ekspor ulang. Penghematan ini belum sepadan dengan pekerjaan dan risiko regresinya.
2. **Pillow inti beserta JPEG/PNG/WebP dan dukungan EXIF.** Validasi di server, konversi, orientasi foto, transparansi, dan proporsi paraf tetap diperlukan meski browser menyiapkan sebagian gambar.
3. **python-docx dan lxml.etree.** Mengganti keduanya dengan pembuat OOXML manual memerlukan pengerjaan ulang generator dan pengujian layout. Fungsi DOCX mandiri dari Word perlu dipertahankan.
4. **Validasi, nomor revisi, backup, rollback, dan penanganan gagal.** Kode-kode ini kecil; memangkasnya tidak memberi penghematan ukuran yang berarti.

Meminifikasi HTML/CSS/JS atau menyederhanakan tampilan akan menghemat sebagian kecil dari folder web yang hanya 0,173 MB. Mengompresi logo 0,392 MB juga berdampak kecil dibanding codec gambar. Keduanya bukan prioritas.

## Simulasi eksklusi yang dilakukan

Pada proses Python sementara, impor AVIF, FreeType/ImageFont, ImageCms, NumPy, Qt/CEF/Tk, serta lxml objectify/HTML diblokir. Instalasi library asli tidak disentuh. Hasilnya sembilan pemeriksaan dasar lolos:

- Unggah JPEG, PNG, dan WebP: tiga pemeriksaan.
- Konversi masing-masing menjadi kanvas paraf 696 × 402: tiga pemeriksaan.
- Orientasi JPEG dengan tag EXIF: satu pemeriksaan.
- Render halaman PDF sintetis ke PNG melalui PDFium tanpa NumPy: satu pemeriksaan.
- Impor generator dengan lxml.etree tanpa modul lxml opsional: satu pemeriksaan.

Ini membuktikan kelayakan awal eksklusi, **belum membuktikan DOCX/PDF lengkap, jendela pywebview, atau kompatibilitas portable**. PyInstaller dan pywebview belum terpasang pada interpreter yang diperiksa; belum ada hasil build yang dapat dijadikan angka ukuran final.

## Arah yang disarankan

Mulai dari satu build Windows x64 terisolasi dengan WebView2 Evergreen, backend EdgeChromium/WinForms, dan runtime .NET yang sudah tersedia sebagai prasyarat sistem. Bawa Python dan kebutuhan inti; eksklusi codec AVIF, modul font/color management yang tidak digunakan, renderer alternatif, NumPy, dan Tk. Periksa daftar berkas yang benar-benar dikumpulkan sebelum menetapkan ukuran akhir. Jangan melakukan rewrite generator atau mengganti mesin PDF hanya untuk mengejar beberapa MB.

Target 45–65 MB berlaku untuk folder program tanpa runtime bersama, Word, arsip pengguna, dan cache kerja. Paket berisi private .NET atau installer offline runtime akan memiliki ukuran berbeda. Target di bawah 20–30 MB belum layak dijanjikan dengan susunan Python/Pillow/lxml/PDFium saat ini; mengejarnya membutuhkan perubahan arsitektur yang lebih besar atau pemindahan dependensi menjadi prasyarat eksternal.

`--onefile` dapat memperkecil berkas distribusi melalui pengarsipan, tetapi tetap mengekstrak komponen ke direktori sementara ketika berjalan. Itu bukan penghapusan dependensi atau pengurangan yang sama pada pemakaian disk saat aktif. Sumber: [cara kerja PyInstaller](https://pyinstaller.org/en/stable/operating-mode.html#how-the-one-file-program-works).

Setelah build nanti, syarat penerimaannya: unggah seluruh format yang didukung, foto EXIF, transparansi/ukuran paraf, DOCX tanpa menjalankan Word, PDF normal/foto/teks panjang, kesamaan pratinjau dengan ekspor, ZIP per tanggal, backup/restore, dan peluncuran tanpa Python terpasang. Rangkaian ini memakai data uji terpisah dan tidak mengubah arsip pengguna.
