# Laporan WFA lokal

Aplikasi ini menyiapkan laporan kinerja WFA dari browser pada laptop sendiri. Berkas kerja disimpan otomatis per bulan. Word, PDF, ZIP laporan, dan cadangan proyek memiliki fungsi berbeda: cadangan proyek dapat dikembalikan ke editor, sedangkan ekspor dipakai sebagai dokumen akhir.

## Membuka aplikasi

Klik **Buka_Web_Laporan_WFA.bat**, lalu buka `http://localhost:8080`. Biarkan jendela server tetap berjalan selama aplikasi dipakai. Membuka launcher lagi akan membuka aplikasi yang sudah berjalan. Hentikan server dengan Ctrl+C pada jendela tersebut.

Kebutuhan: Windows, Python 3.11 atau lebih baru, dan browser modern. Lingkungan yang diuji memakai Python 3.14.4. Pasang komponen sekali dari folder proyek:

```powershell
python -m pip install -r requirements.txt
```

Microsoft Word desktop diperlukan untuk PDF, pratinjau, ZIP dokumen, dan simpan seluruh dokumen. Unduhan DOCX dapat dibuat tanpa menjalankan Word. Semua proses berlangsung lokal.

Versi desktop portable memakai WebView2 Evergreen. Unduh paket rilis terbaru dari [GitHub Releases](https://github.com/ilhampoetra70-ai/laporan-wfa/releases), ekstrak berkas ZIP, lalu buka **Laporan WFA.exe**. Python dan Node sudah tidak diperlukan pada paket tersebut. Panduan kebutuhan Windows, lokasi data, dan pembaruan ada di [PORTABLE.md](PORTABLE.md).

## Mengisi laporan

1. Pilih bulan dari daftar **Laporan tersimpan**, atau buat periode baru melalui **Pengaturan jadwal**.
2. Jadwal baru menyediakan tanggal dan rencana bawaan; rincian serta output kosong. Isi pekerjaan yang dilakukan atau pilih preset secara sengaja.
3. Edit langsung pada tabel, atau gunakan **Edit** pada kartu. Periksa status **Tersimpan di laptop ini** sebelum menutup aplikasi.
4. Terapkan perubahan profil melalui **Simpan profil**. Profil pada bulan lain tetap mengikuti data yang disimpan untuk bulan tersebut.
5. Tinjau dokumen lalu ekspor. Daftar kegiatan yang belum lengkap disebutkan sebelum ekspor. Foto/paraf yang hilang menghentikan ekspor dengan petunjuk perbaikan.

Preset yang memakai `{tanggal}` atau `{hari}` mengikuti tanggal saat diterapkan. Template yang dikenali tetap mengikuti perubahan tanggal dalam editor. Teks tanggal yang diketik manual perlu diperiksa; aplikasi memperingatkan bila salinan/perubahan tanggal masih menyebut tanggal sebelumnya.

## Cadangan dan pemulihan

- **Cadangkan proyek** mengunduh ZIP berisi seluruh periode, profil bawaan, preset/saran, serta foto dan paraf yang dirujuk. Simpan salinannya di tempat lain.
- **Pulihkan berkas** menerima ZIP proyek atau JSON salinan perubahan. Periode yang sama diperbarui; periode lain tetap ada. Sebelum pemulihan, versi lama dicadangkan. ZIP diperiksa seluruhnya sebelum diterapkan.
- **Riwayat pemulihan** menyediakan versi sebelum hapus kegiatan, kosongkan isian, buat ulang jadwal, dan pemulihan periode. Versi yang dipulihkan menjadi revisi baru.
- Saat dua tab mengubah bulan yang sama, tab dengan revisi lama akan ditolak. Gunakan **Simpan salinan perubahan**, lalu muat versi terbaru. Gabungkan isian yang dibutuhkan secara sadar; tidak ada penimpaan otomatis.
- Saat disk gagal atau server terputus, perubahan tertahan di halaman dan salinan browser bila tersedia. Tombol **Coba lagi / muat versi terbaru** mencoba penyimpanan kembali. Jangan tutup halaman sebelum statusnya jelas.

Draf browser versi lama dimigrasikan sekali pada origin yang sama. Jika periode tujuan sudah ada, berkas lokal dipakai dan draf lama disalin ke `data/backups/migrasi-browser-*.json`. Browser tidak membagikan penyimpanannya antar-origin: buka alamat/port lama sekali untuk mengambil draf yang hanya ada di sana. Setelah tersimpan lokal, `localhost` dan `127.0.0.1` mengakses berkas bulan yang sama.

## Lokasi berkas

| Lokasi | Isi |
|---|---|
| `data/workspaces/YYYY-MM.json` | Berkas kerja bulanan dan nomor revisi |
| `data/settings.json` | Profil bawaan, preset, dan saran |
| `data/documentation/` | Foto dan paraf asli yang dipakai aplikasi |
| `data/backups/` | Riwayat perubahan, migrasi, dan cadangan sebelum pemulihan |
| `data/logs/server.log` | Kesalahan dan tahapan render Word |
| `exports/YYYY-MM-waktu-id/` | Satu versi ekspor lengkap beserta manifest checksum |

Setiap **Simpan seluruh dokumen** menghasilkan folder versi baru. Kegagalan penyalinan tidak mengganti versi lama. Foto yang dilepas dari kegiatan tetap berada di folder data; aplikasi tidak menghapus arsip otomatis. Untuk menyalin seluruh data secara manual, hentikan server dahulu lalu salin folder `data` dan `exports`.

Jika Word gagal, baca status kesalahan dan `data/logs/server.log`; periksa dialog atau aktivasi Word lalu coba lagi. DOCX tetap tersedia. Batas render standar 90 detik. Aplikasi hanya membersihkan proses WINWORD yang kepemilikannya dapat dibuktikan; tidak menghentikan seluruh Word milik pengguna. Gangguan sebelum identitas pekerja diperoleh dapat membutuhkan penutupan dialog secara manual.

Server hanya mendengarkan `127.0.0.1`. Folder data dikunci untuk satu proses server; port yang dipakai aplikasi lain menghasilkan pesan kesalahan. Penggunaan oleh beberapa orang melalui jaringan berada di luar rancangan ini.

## Pemeriksaan pengembang

Semua pemeriksaan utama memakai server, data, ekspor, dan browser sementara. Data pengguna tidak dijadikan fixture.
Pemeriksaan browser memerlukan Node.js 20 atau lebih baru; Node tidak diperlukan untuk menjalankan aplikasi.

```powershell
python scripts/check-workspaces.py
python scripts/check-launcher.py
npm install
npx playwright install chromium
npm run test:ui
python -m pip install -r requirements-dev.txt
npm run test:exports
```

Uji ekspor menjalankan Word sungguhan dan membandingkan piksel pratinjau, PDF, serta render ulang DOCX untuk isi normal, foto, teks panjang, dan paraf. Suite browser memeriksa simpan lokal, konflik, pemulihan, formulir tertunda, saran, lampiran, dan viewport. Hasil dan tangkapan layar ditulis ke folder sementara yang tercetak di terminal.

`scripts/ui-smoke.cjs` menjadi pintasan ke suite browser saat ini. Modul pemeriksaan lama yang belum digunakan suite ini merekam kontrak sebelum penyimpanan per bulan, termasuk asumsi Oktober 2026 dan draf per browser. Gunakan suite utama di atas untuk versi ini. Pemeriksaan PDF splitter tetap terpisah dari web laporan.

Pengaturan teknis opsional: `WFA_DATA_DIR`, `WFA_EXPORT_DIR`, `WFA_RENDER_TIMEOUT`; direktori data harus dapat ditulis. Gunakan `python server.py 8080 --no-browser` untuk menjalankan server tanpa membuka tab.

## Privasi (Privacy Policy)

Laporan WFA dirancang sepenuhnya **lokal / offline-first**:
- Seluruh data profil, laporan WFA, dokumen lembur, foto dokumentasi, dan paraf disimpan hanya pada komputer pengguna (`data/` dan `exports/`).
- Aplikasi **tidak mengumpulkan, melacak, atau mengirim data pribadi maupun telemetri** ke server eksternal mana pun.
- Koneksi jaringan hanya dilakukan secara opsional ketika pengguna memeriksa atau mengunduh pembaruan aplikasi dari GitHub Releases (dapat dinonaktifkan pada pengaturan pembaruan).

## Code Signing Policy

Free code signing on Windows is provided by [SignPath.io](https://signpath.io/), using a certificate by the [SignPath Foundation](https://signpath.org/) (program *open-source* dalam proses pengajuan/integrasi).

- **Committers & Reviewers**: Maintainer repositori `ilhampoetra70-ai/laporan-wfa`.
- **Approvers**: Pemilik repositori (`ilhampoetra70-ai`).
- **Build & Release Pipeline**: Seluruh paket rilis resmi dibangun secara otomatis dan transparan dari tag rilis `v*.*.*` melalui [GitHub Actions](.github/workflows/release.yml) tanpa intervensi biner manual.

## Lisensi (License)

Proyek ini dirilis sebagai perangkat lunak sumber terbuka (*open source*) di bawah lisensi **MIT** — lihat berkas [LICENSE](LICENSE).
