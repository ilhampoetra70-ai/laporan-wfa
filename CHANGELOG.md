# Changelog

Semua perubahan penting pada aplikasi **Laporan WFA** dicatat pada berkas ini.

Format mengikuti [Keep a Changelog](https://keepachangelog.com/id-ID/1.1.0/),
dan penomoran versi mengikuti [Semantic Versioning](https://semver.org/).

## [Unreleased]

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
