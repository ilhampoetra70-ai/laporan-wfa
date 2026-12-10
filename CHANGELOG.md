# Changelog

Semua perubahan penting pada aplikasi **Laporan WFA** dicatat pada berkas ini.

Format mengikuti [Keep a Changelog](https://keepachangelog.com/id-ID/1.1.0/),
dan penomoran versi mengikuti [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [1.2.3] - 2026-12-10

### Fixed
- Memperbaiki bug di mana isian profil pada dialog pengaturan awal tertimpa kembali oleh data default (`Nama Pegawai`) akibat `activateWorkspace()` memulihkan snapshot sesi lama (`restoreLastSession`) setelah wizard selesai, serta membatalkan timer autosave tertunda sebelum menyimpan onboarding.
- Menyinkronkan profil pengguna baru ke seluruh workspace WFA maupun Dokumen Lembur yang masih berstatus placeholder default, serta memperbarui label unit kerja pada header aplikasi secara dinamis.

### Changed
- Mendesain ulang panduan pengaturan awal menjadi **modal khusus 5 langkah terfokus** (1. Identitas pegawai, 2. Jabatan & unit kerja, 3. Atasan langsung, 4. Dokumentasi & paraf opsional, 5. Jadwal awal & konfirmasi dengan tombol cepat **Ubah** per bagian), lengkap dengan progress bar, auto-fokus, navigasi tombol `Enter`, dan perlindungan penutupan tidak sengaja (`closedby="none"`).

## [1.2.2] - 2026-12-09

### Fixed
- Memperbaiki posisi popover saran isian (`#autofill-popup`) agar tidak menutupi kolom teks yang sedang diketik, termasuk saat skala zoom tampilan diubah (`80%`–`130%`), menggunakan CSS Anchor Positioning (`position-area: block-end span-inline-end` + `position-try-fallbacks`) serta fallback JavaScript yang menyesuaikan nilai `zoom`.

### Changed
- Selector bulan pada **Laporan tersimpan** (`#saved-period`) kini langsung membuka periode terpilih saat diubah tanpa perlu mengklik tombol **Buka**.

## [1.2.1] - 2026-12-07

### Fixed
- Memperbaiki galat `Failed to resolve Python.Runtime.Loader.Initialize` saat aplikasi Portable diunduh dan diekstrak di komputer Windows lain (blokir *Mark of the Web* pada `.NET Framework`):
  - Menyertakan berkas `Laporan WFA.exe.config` (`<loadFromRemoteSources enabled="true" />`) di sebelah `Laporan WFA.exe` pada setiap paket Portable.
  - Menghapus atribut `Zone.Identifier` (*Mark of the Web*) secara otomatis pada berkas `.dll`, `.pyd`, `.exe`, dan `.config` sebelum inisialisasi `pythonnet` / WebView2.
  - Menambahkan pemeriksaan awal ketersediaan `.NET Framework 4.6.2+` dan pesan diagnostik bahasa Indonesia yang jelas apabila runtime gagal dimuat.

## [1.2.0] - 2026-12-05

### Added
- **Mode Gelap & Mode Terang (Dark/Light Mode)** di seluruh antarmuka aplikasi (`web/theme.js` & `web/style.css`):
  - Mengikuti preferensi sistem secara otomatis secara bawaan (`color-scheme: light dark`) dengan skrip pencegahan kilatan awal (*FOUC prevention*).
  - Tombol cepat pergantian tema di bilah header (`#btn-theme-toggle`) serta pemilih 3 mode (`Sistem`, `Terang`, `Gelap`) di menu **Pengaturan**.
  - Tokenisasi warna penuh untuk tabel, formulir, kartu ringkasan, modal editor, wizard onboarding, dialog pembaruan, scrollbar, serta menjaga kanvas pratinjau dokumen/cetak dan kotak paraf tetap berlatar terang.

## [1.1.2] - 2026-12-05

### Fixed
- Memperbaiki kegagalan senyap pada peluncuran skrip PowerShell *atomic swap* latar belakang (`launch_swap_script`): mengganti kombinasi flag Windows yang saling bertentangan (`CREATE_NO_WINDOW | DETACHED_PROCESS`) menjadi `CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP` agar `apply-update.ps1` benar-benar dieksekusi setelah aplikasi keluar.
- Menambahkan jeda stabilisasi 1 detik setelah proses utama keluar, percobaan ulang penghapusan berkas terkunci sementara, serta pencatatan log proses swap ke `data/logs/updater-swap.log`.

## [1.1.1] - 2026-12-05

### Fixed
- Mengatasi kegagalan ekstraksi dan swap pembaruan (`Errno 2 / FileNotFoundError`) di Windows ketika folder aplikasi berada pada jalur bersarang yang melebihi batas 260 karakter (`MAX_PATH`), misalnya berkas `lxml/isoschematron/.../iso_schematron_skeleton_for_xslt1.xsl`:
  - `safe_extract_zip()` kini membuka folder pembungkus terluar ZIP sebelum menulis ke disk dan memakai jalur panjang Windows (`\\?\`).
  - Folder staging pembaruan dipindahkan ke direktori sementara sistem yang singkat (`%TEMP%\wfa-upd\`).
  - Skrip PowerShell *atomic swap* memakai `robocopy` dan API jalur panjang `\\?\` untuk pencadangan, penukaran, dan *rollback*.

## [1.1.0] - 2026-12-05

### Added
- **Wizard Pengaturan Awal Profil (3 Langkah)** untuk pengguna baru (`web/onboarding.js` & `POST /api/onboarding/complete`):
  - Langkah 1: Pengisian identitas pegawai (`Nama`, `PNS/PPPK`, `NIP/NIPPPK`, `Jabatan`, `Unit kerja`) plus tombol pintas **Impor cadangan (.zip)** untuk pindahan dari komputer lain.
  - Langkah 2: Pengisian atasan langsung, NIP atasan, kota penandatanganan, kop instansi (otomatis mengisi default **Dokumen Lembur**), tautan dokumentasi, dan unggah paraf atasan.
  - Langkah 3: Pemilihan bulan/tahun awal, hari WFA mingguan, dan ringkasan profil sebelum memulai.
- Tombol **Jalankan wizard profil** pada menu **Pengaturan** untuk mengulang panduan kapan saja.

### Changed
- Membersihkan nilai bawaan pribadi pada `DEFAULT_PEGAWAI` dan `DEFAULT_LEMBUR_HEADER` menjadi placeholder generik yang aman untuk distribusi publik.
- Pengguna lama dari `v1.0.0` (yang sudah memiliki `data/settings.json` atau laporan tersimpan) tidak terganggu oleh popup wizard saat memperbarui ke `v1.1.0`.

## [1.0.0] - 2026-12-05

### Added
- Manajemen laporan kinerja WFA bulanan berbasis ruang kerja lokal (`data/workspaces/YYYY-MM.json`) dengan deteksi konflik revisi dan riwayat pemulihan otomatis.
- Modul **Dokumen Lembur** lengkap: pembuatan SPKL, Daftar Hadir Lembur, Laporan Pelaksanaan Lembur, foto dokumentasi, ekspor Excel (`.xlsx`), Word (`.docx`), PDF, dan paket ZIP.
- Paket desktop Windows x64 Portable berbasis **WebView2 Evergreen** (`Laporan WFA.exe`) dengan dialog simpan native dan pemisahan folder data (`data/`, `exports/`).
- Sistem penomoran versi terpusat (`app_version.py`) beserta metadata Windows EXE (`packaging/version_info.py`).
- Sistem pembaruan 1-klik yang aman (`app_updater.py` & `update_dialog.py`):
  - Deteksi otomatis mode **Portable** vs **Source**.
  - Jalur pemeriksaan bebas batas rate-limit GitHub API melalui `latest.json` rilis publik, dengan fallback GitHub API (termasuk dukungan token opsional), Manifest URL / folder jaringan, dan pasang dari berkas ZIP lokal (offline).
  - Verifikasi integritas **SHA-256** dan perlindungan ekstraksi terhadap serangan *Zip-Slip*.
  - Skrip PowerShell *atomic swap* dengan pencadangan otomatis, perlindungan folder data pengguna (`data/`, `exports/`, `.git/`, konfigurasi), verifikasi entry-point, dan *rollback* otomatis bila gagal.
- Skrip rilis satu perintah (`packaging/rilis_versi.py` & `Rilis_Versi.bat`) dan alur CI/CD otomatis via GitHub Actions (`.github/workflows/release.yml`).
