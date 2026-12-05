---
name: Laporan WFA
description: Ruang kerja laporan kinerja lokal, minimal profesional dengan putih dan merah.
colors:
  accent: "#b42332"
  accent-hover: "#921c29"
  accent-soft: "#fff1f2"
  ink: "#24272d"
  muted: "#656a73"
  line: "#e7e7e9"
  surface: "#fff"
  canvas: "#f7f8fa"
  green: "#28714d"
typography:
  headline: {fontFamily: '"Segoe UI", system-ui, sans-serif', fontSize: "30px", fontWeight: 700, lineHeight: 1.25, letterSpacing: "-.025em"}
  title: {fontFamily: '"Segoe UI", system-ui, sans-serif', fontSize: "19px", fontWeight: 650, lineHeight: 1.4, letterSpacing: "-.015em"}
  body: {fontFamily: '"Segoe UI", system-ui, sans-serif', fontSize: "14px", fontWeight: 400, lineHeight: 1.6}
  label: {fontFamily: '"Segoe UI", system-ui, sans-serif', fontSize: "12px", fontWeight: 600}
rounded: {small: "6px", control: "7px", card: "9px", container: "12px"}
spacing: {xs: "8px", sm: "12px", md: "16px", lg: "24px", xl: "28px", page: "48px"}
components:
  button-primary: {backgroundColor: "{colors.accent}", textColor: "{colors.surface}", rounded: "{rounded.control}", padding: "9px 15px"}
  button-primary-hover: {backgroundColor: "{colors.accent-hover}"}
  field: {backgroundColor: "{colors.surface}", rounded: "{rounded.control}", padding: "10px 12px"}
  activity-card: {backgroundColor: "{colors.surface}", rounded: "{rounded.card}", padding: "20px"}
  workspace: {backgroundColor: "{colors.surface}", rounded: "{rounded.container}"}
---

# Design System: Laporan WFA

## Overview

**Creative North Star: "Minimal profesional putih–merah, susunan lama"**

Empat bidang ringkasan, tiga tab, dan pilihan tabel/kartu mempertahankan susunan yang dikenal. Putih menjadi bidang kerja, abu-abu membentuk hierarki, merah menandai tindakan utama dan pilihan aktif.

**Key Characteristics:**
- Hierarki tenang, tindakan berlabel jelas, ikon SVG lokal.
- Segoe UI dan aset lokal; antarmuka tanpa dependensi runtime eksternal.
- Editor terpisah dari pratinjau dokumen resmi.

Sumber: `web/index.html`, `web/style.css`, `web/workspace.js`, `web/persistence.js`, `web/app.js`, `project_store.py`, `generator.py`, `report_export.py`, `scripts/word-export.ps1`. Jalankan `Buka_Web_Laporan_WFA.bat`. Berkas kerja per bulan disimpan otomatis di laptop, sedangkan browser menyimpan salinan sementara dan keadaan antarmuka. PDF/pratinjau memerlukan Microsoft Word desktop; unduhan DOCX tersedia tanpa menjalankan Word. Seluruh proses lokal, dengan server pada loopback.

## Colors

**Primary:** `accent` untuk merek, ekspor, tab aktif, dan fokus; `accent-hover` untuk hover; `accent-soft` untuk pilihan hari dan tindakan hapus. **Neutral:** `surface` untuk bidang kerja, `canvas` untuk latar, `ink` untuk teks utama, `muted` untuk bantuan/metadata, dan `line` untuk pemisah. `green` terbatas pada indikator lokal/tersimpan.

**The Action Rule.** Pertahankan satu aksen merah untuk tindakan dan status aktif; gunakan tombol sekunder untuk tindakan pendamping.

## Typography

Peran font mengikuti frontmatter. Tabel/tombol memakai teks (13px), metadata umumnya (12px); tanggal dan ringkasan memakai angka tabular. Judul halaman mengecil menjadi (26px) pada layar kecil. Dokumen resmi memakai Arial dan ukuran cetak tersendiri.

## Layout

Kontainer maksimum (1536px), tepi desktop (48px). Pada lebar maksimal (900px), ringkasan empat kolom menjadi dua, kartu dua kolom menjadi satu. Pada maksimal (600px), tepi halaman (16px), formulir satu kolom, tombol utama minimal (42px), dan tab dapat digeser.

Tanpa preferensi tersimpan, maksimal (760px) memulai dengan kartu; pilihan pengguna diingat. Tabel minimum (990px) bergulir di dalam panel. Dialog editor/preset maksimum (720px), pratinjau (1280px); isi bergulir dengan header/footer tetap terjangkau. Pratinjau menampilkan hasil render PDF utuh dengan pilihan Sesuaikan layar atau Ukuran asli (1344px/14 inci), tanpa menyusun ulang tabel di browser.

## Elevation & Depth

Panel/kartu datar memakai bidang putih dan garis tipis. Bayangan terbatas pada menu ekspor, dialog, toast, lembar pratinjau, serta pilihan tampilan aktif. Backdrop menggelapkan halaman saat dialog terbuka. Nilai bayangan/gerak ada di `.impeccable/design.json`.

## Shapes

Sudut kontrol, kartu, dan panel mengikuti token rounded; pemisah (1px). Avatar/titik status berupa lingkaran. Ikon garis standar (18px), ikon kecil (15px).

## Components

- **Tombol/isian:** tombol utama merah, sekunder putih bergaris, pelengkap berupa teks. Transisi (.16s); fokus keyboard umum berupa garis merah (3px), jarak (3px). Isian memiliki fokus tersendiri yang terlihat; label tetap ditampilkan. Chip hari memakai checkbox dan bidang merah lembut saat dipilih.
- **Navigasi/daftar:** Kegiatan harian, Pengaturan jadwal, Pegawai & atasan. Tab aktif bergaris bawah, mendukung panah/Home/End. Ringkasan periode dan avatar menjadi pintasan. Pencarian/filter hanya mengubah daftar; tabel menyediakan isian langsung untuk rencana, rincian, dan output; kartu tetap menyediakan Edit dan Pratinjau per tanggal. Keadaan kosong memiliki tindakan pemulihan.
- **Edit langsung di tabel:** tiga kolom teks tersimpan ke draf pada setiap input. Baris tabel bergantian putih dan biru muda (#e7effa), dengan header biru (#dce8f5) serta hover yang mempertahankan kontras teks. Memperbarui kolom tidak merender ulang tabel, sehingga posisi kursor dan fokus tetap terjaga. Tampilan kartu mengikuti perubahan yang sama.
- **Preset rencana hasil kerja:** dropdown tersedia pada setiap baris tabel dan editor kartu. `Kelola preset` menyediakan jenis Rencana hasil kerja serta Rincian & output kegiatan. Preset rencana dapat ditambah, diubah, dihapus, atau dibuat dari teks baris saat ini. Penerapan hanya mengisi rencana; textarea tabel disembunyikan saat preset dipilih, termasuk Rencana bawaan. Pilihan Tulis sendiri menampilkan kembali textarea beserta teks yang sudah ada. Nilai tetap tersimpan dan diekspor saat textarea tersembunyi. Mengubah/menghapus katalog tidak mengganti teks pada kegiatan yang sudah ada. Katalog disimpan di `data/settings.json` dan dicerminkan ke browser; katalog kosong tidak diisi ulang otomatis.
- **Autofill & saran:** saran lokal tersedia pada rencana manual, rincian, dan output di tabel maupun editor. Daftar berasal dari teks kegiatan/preset dan mempelajari isian tabel setelah blur, atau editor setelah Simpan. Pilih lewat klik/sentuhan atau panah lalu Enter; Enter tanpa pilihan tetap membuat baris baru, Esc menutup saran terlebih dahulu, Tab tidak menerapkan isian. `Kelola preset → Autofill & saran` menyediakan tambah/ubah/hapus, filter/pencarian, aktif/nonaktif per saran, serta sakelar saran dan pembelajaran. Setiap baris dropdown memiliki ikon hapus terpisah (area sentuh 44 px); setelah konfirmasi, saran dihapus tanpa mengisi atau mengubah kolom, dan daftar sisanya tetap bisa dipakai. Keyboard: pilih dengan panah lalu Shift+Delete untuk menghapus. Pembatalan/kegagalan penyimpanan mempertahankan saran. Penghapusan menandai teks agar tidak dipelajari ulang otomatis; kegiatan yang sudah ada tidak diubah. Template `{hari}`/`{tanggal}` mengikuti tanggal baris. Daftar disimpan pada `wfa_autofill_v1`; riwayat otomatis berhenti bertambah pada 300 entri. Popup memakai popover native agar tidak terpotong panel atau tertutup dialog.
- **Kosongkan/pulihkan isian:** tindakan berada di menu Tindakan lain. Konfirmasi menjelaskan bahwa seluruh teks periode dikosongkan, termasuk baris yang difilter. Cadangan browser per bulan mendukung Pulihkan isian; penyimpanan lokal juga mencatat versi sebelum perubahan dalam Riwayat pemulihan. Jadwal, profil, preset, serta saran tetap ada.
- **Sesi terakhir:** `wfa_last_session_YYYY-MM` melengkapi berkas kerja dengan tab, tampilan, pencarian/filter, posisi gulir, mode manual, isian profil/jadwal, dan editor yang belum diterapkan. Penulisan metadata ditunda singkat. Editor/profil yang dipulihkan tetap berupa draf sampai pengguna menekan Simpan. Status bawah daftar menunjukkan penyimpanan berkas lokal, nomor revisi, atau kegagalannya. Konflik menampilkan pilihan menyimpan salinan perubahan dan memuat versi terbaru.
- **Berkas kerja dan cadangan:** panel Laporan tersimpan membuka periode, mengunduh ZIP proyek, memulihkan ZIP/JSON, dan membuka riwayat. Preset/saran disimpan di `data/settings.json`; cache browser melengkapi data lokal. Jadwal baru memakai periode pilihan dan mengosongkan rincian/output. Template tanggal dipertahankan saat diterapkan, disalin, atau dijadikan preset baru. Profil historis per bulan tetap mengikuti berkas periode tersebut.
- **Paraf atasan:** opsi Gambar paraf atasan tersedia pada Pegawai & atasan → Atasan & pengesahan. Mendukung JPG/PNG/WebP sampai 10 MB, pratinjau area tanda tangan, penggantian, dan Hapus paraf. Berkas diunggah lokal sebagai PNG transparan dalam kanvas transparan 696×402 px; ukuran cetak dihitung terpisah dengan rasio sumber terjaga. Profil hanya menyimpan `paraf_id`; pengunggahan/pelepasan baru diterapkan pada seluruh laporan setelah Simpan profil. Referensi yang belum disimpan ikut pemulihan sesi profil. Kegagalan unggah mempertahankan paraf sebelumnya. Saat unggah berlangsung tombol simpan dinonaktifkan; meninggalkan formulir membatalkan hasil unggah terlambat. Word menempatkan gambar pada baris tanda tangan tabel pengesahan, di antara jabatan dan nama atasan, diperbesar proporsional dengan batas lebar kolom dikurangi 24 pt (3,17 inci) dan tinggi 1,5 inci; kanvas yang sudah tersimpan tampil sekitar 2,60×1,50 inci. Paragraf memakai tinggi baris otomatis agar gambar utuh. PDF/pratinjau/ZIP/simpan lokal memakai sumber Word yang sama; tanpa paraf, ruang tanda tangan kosong tetap tersedia. Melepas referensi tidak menghapus berkas sumber. Penyesuaian ukuran diverifikasi ulang melalui 15 alur paraf dan pemeriksaan fisik Word/PDF/pratinjau/ZIP/simpan lokal; empat sudut utuh, tetap di tengah kolom dan di atas nama, tanpa halaman tambahan pada laporan uji.
- **Dokumentasi hasil kerja:** ikon gambar pada Aksi setiap baris/kartu membuka modal unggah (maksimum 760 px). Mendukung JPG, PNG, WebP sampai 10 MB dan 5 gambar per kegiatan; tampilkan thumbnail, nama, ukuran cetak, serta tombol lepas sebelum Simpan. Tinggi cetak tetap 3,3 inci (8,382 cm); lebar mengikuti rasio asli tanpa crop/distorsi. Setiap gambar mendapat satu halaman lampiran setelah dua halaman laporan. Gambar terlalu lebar (>3,8:1) ditolak agar ukuran tetap muat pada Legal landscape. Word mengunci aspek pada tinggi 3,3 inci; PDF dan halaman pratinjau berasal dari hasil render Word yang sama (237,6 pt). Hitungan halaman mencakup lampiran di ringkasan/pratinjau/ekspor. Berkas disimpan di `data/documentation` dengan ID hash; draf hanya menyimpan referensi. Unggahan gagal/penyimpanan draf gagal mempertahankan pilihan untuk dicoba kembali. Melepas gambar hanya melepas kaitan kegiatan; berkas sumber dipertahankan. File hilang menghentikan ekspor dengan petunjuk unggah ulang. Paragraf gambar memakai tinggi baris otomatis (single), agar tidak mewarisi tinggi teks exact 12 pt yang dapat memotong inline picture. Regresi dicek melalui `scripts/check-documentation-visibility.py`: empat sudut berwarna harus benar-benar tampak pada gambar lanskap, potret, dan rasio lebar 3,8:1 di PDF/pratinjau/ZIP/simpan lokal, serta aturan paragraf dan ukuran pada Word. Bukti: `.impeccable/review/documentation-visibility/checks.json`.
- **Dialog native:** editor, dokumentasi, pratinjau, dan pengelola preset memakai `<dialog>`; tutup/Escape/backdrop melewati pemeriksaan perubahan yang belum disimpan. Feedback ditempatkan pada dialog aktif bila ada.
- **Ekspor dan pratinjau:** `generator.build_docx_document` menjadi satu sumber tata letak. Arial, jarak paragraf, grid/lebar tabel tetap, serta batas halaman diatur di Word; tabel tidak memakai autofit. Worker Word COM tersembunyi mengonversi DOCX tersebut menjadi PDF. Pratinjau berupa halaman PDF yang dirender PDFium, dilengkapi teks aksesibel, status menunggu, pesan gagal, Coba lagi, dan pembatalan hasil terlambat. Buka / cetak PDF membuka berkas PDF yang sama, sehingga cetak tidak menyusun ulang HTML. PDF per tanggal dipisahkan pada bookmark awal kegiatan dari dokumen gabungan, termasuk bila teks meluber ke halaman tambahan. ZIP dan simpan lokal memakai hasil render yang sama, bukan renderer alternatif. Cache proses dibatasi delapan laporan dan hilang setelah server dimulai ulang. Ringkasan memberi label Perkiraan sebelum render dan Jumlah aktual sesudahnya; perubahan teks membatalkan hitungan aktual lama. Ekspor selalu seluruh periode terlepas dari filter. Kegagalan Word ditampilkan, tanpa beralih diam-diam ke tata letak lain.
- **Dokumen/status:** Legal landscape dengan dua bagian laporan per kegiatan dan lampiran gambar; teks panjang dapat menambah halaman sesuai hasil pagination Word; penilaian 1–5 kosong untuk atasan. Cetak hanya lembar resmi. Tampilkan status simpan draf, kegagalan simpan/muat/ekspor, Coba lagi, serta toast yang dapat ditutup. Hormati reduced motion.
- **Dokumen Lembur (`web/lembur.js`, `lembur_store.py`, `lembur_generator.py`, `lembur_export.py`):** pengalih modul pada header (`Laporan WFA` / `Dokumen Lembur`, bawaan tetap `Laporan WFA`) menyimpan berkas periode terpisah di `data/lembur/YYYY-MM.json` dan ikut dicadangkan/dipulihkan pada ZIP proyek. Mendukung Laporan Pelaksanaan Lembur A4 potret (2 halaman per laporan: uraian + TTD pelaksana, lalu halaman `DOKUMENTASI` foto), serta SPKL & Daftar Hadir Lembur A4 lanskap dalam format DOCX, PDF (lewat Word COM dan pratinjau PDFium), Excel `.xlsx` (`openpyxl`), paket ZIP, dan simpan terversi lokal.

## Do's and Don'ts

- **Do** pertahankan empat ringkasan, tiga tab, tabel/kartu, struktur dokumen, label Indonesia, fokus terlihat, dan nama aksesibel tombol ikon.
- **Do** verifikasi dengan `rtk proxy python scripts/check-workspaces.py`, `rtk proxy python scripts/check-launcher.py`, `rtk proxy node scripts/ui-regressions.cjs`, dan `rtk proxy python scripts/check-exports.py`. Semua suite utama mengisolasi server/data; suite ekspor memerlukan Word sungguhan. `scripts/ui-smoke.cjs` menjadi pintasan suite browser terbaru.
- **Don't** menyamakan draf browser dengan arsip atau menjanjikan filter membatasi ekspor; jangan menambah aset CDN, memperkecil bantuan, atau menghilangkan fokus demi tampilan ringan.

Bukti pemeriksaan versi saat ini dicatat dalam `IMPLEMENTASI_AUDIT_WFA_2026.md` dan `.impeccable/review/audit-implementation-20261107/`. Bukti lain di `.impeccable/review/` berasal dari pengembangan sebelumnya; jumlah pemeriksaannya bukan hasil suite versi saat ini.
