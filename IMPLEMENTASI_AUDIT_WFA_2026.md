# Pelaksanaan perbaikan audit web Laporan WFA

Pemeriksaan dan implementasi: 7 November 2026. Aplikasi tetap berupa web lokal untuk satu laptop. Pengemasan portable ditunda. Tampilan utama, struktur dokumen resmi, ukuran gambar, dan paraf dipertahankan.

## Perubahan yang sudah diterapkan

| Temuan | Perubahan | Bukti pemeriksaan |
|---|---|---|
| Server terbuka ke jaringan dan jalur traversal dapat membaca sumber | Bind `127.0.0.1`, pemeriksaan Host/Origin, tanpa CORS bebas, daftar aset web yang diizinkan | Uji HTTP menolak traversal/host/origin; server aktif hanya mendengarkan loopback |
| Satu draf browser mudah hilang atau tertimpa tab lain | JSON per bulan di `data/workspaces`, penulisan atomik, nomor revisi, konflik 409 | Perubahan tab A bertahan, tab B ditolak; cache browser dihapus tanpa menghapus laporan |
| Pembuatan jadwal mengganti periode dan mengisi pekerjaan yang belum dilakukan | Periode terpisah, buka laporan yang sudah ada, konfirmasi buat ulang, rincian/output baru kosong | Uji browser membuat bulan lain tanpa mengubah bulan sebelumnya |
| Tanggal dalam teks salinan/preset tertinggal | Simpan asal template `{tanggal}`/`{hari}`, hitung ulang saat tanggal berubah, peringatan untuk rujukan manual tanggal lama | Uji pergantian tanggal, preset tersimpan, saran keyboard, dan konfirmasi rujukan manual |
| Input API yang tidak valid memutus koneksi | Validasi struktur, tahun/bulan/tanggal, tanggal unik, hari unik, teks, URL, dan referensi gambar | Respons JSON 400 untuk input salah; server tetap melayani permintaan berikutnya |
| Salin ekspor berurutan dapat mencampur versi | Folder penampung lalu pemindahan folder lengkap; versi baru setiap ekspor; checksum isi | Kegagalan penyalinan mempertahankan ekspor lama; dua ekspor nyata lengkap dengan checksum benar |
| Seluruh ekspor bergantung pada Word | DOCX dibuat langsung dari builder yang sama; Word hanya diperlukan untuk hasil render | DOCX tetap berhasil saat renderer gagal atau sibuk dalam uji terkontrol |
| Render sulit ditelusuri dan beberapa permintaan dapat bertabrakan | Satu pekerja render, batas waktu, log tahapan, status sibuk, cache delapan laporan, pembersihan hasil gagal | HTTP/penyimpanan tetap responsif ketika render dikunci; ekspor Word nyata dan pratinjau lolos |
| Belum ada cadangan proyek yang dapat diedit kembali | ZIP seluruh periode/pengaturan/aset yang dirujuk, manifest SHA-256, validasi sebelum terapkan, salinan sebelum pemulihan | Cadangan rusak/path traversal ditolak; foto/paraf dan isian pulih; JSON rusak/gambar hilang dapat diperbaiki dari ZIP sehat |
| Pemulihan terhenti dapat meninggalkan sebagian periode berubah | Jurnal pemulihan dan rollback sebelum server menerima pekerjaan setelah restart | Simulasi gagal tulis dan pemulihan jurnal mengembalikan byte JSON sebelumnya |
| Profil/preset bergantung pada browser | Pengaturan di disk, revisi pengaturan, profil laporan disimpan per periode | Katalog saran tetap ada setelah cache dihapus; konflik pengaturan dan snapshot penghapusan diuji |
| Perubahan tertunda belum memiliki pemulihan yang jelas | Status simpan lokal, panel gagal/konflik, unduh salinan JSON, pemulihan input tertunda dari browser, riwayat sebelum tindakan penggantian | Simulasi disk gagal, reload, editor/profil belum diterapkan, hapus/pulihkan, dan reset/undo lolos |
| Draf browser lama dapat terabaikan saat berpindah model penyimpanan | Migrasi sekali, salinan mentah termasuk katalog lama, periode lokal yang sudah ada tidak ditimpa | Draf valid berpindah ke JSON bulanan; draf rusak ditahan dan dapat dipulihkan lewat berkas sehat |
| Tindakan berisiko terlalu dekat dengan pekerjaan rutin | Kosongkan isian berada dalam Tindakan lain; bantuan sesuai tabel/kartu; toast dibatasi tiga | Pemeriksaan desktop/mobile dan uji aksi reset/undo |
| Peluncuran dan dependensi tidak terdokumentasi | Launcher memeriksa komponen, requirements dipatok, satu proses per folder data, port eksplisit, README | Pengujian subprocess membuktikan buka ulang, penolakan port lain, dan persistensi setelah restart |

## Hasil pemeriksaan

- `scripts/check-workspaces.py`: **11 uji lolos**. Mencakup keamanan HTTP, validasi, kegagalan simpan, revisi, cadangan/rollback, pengaturan, dan ekspor transaksional. Uji kegagalan/sibuk renderer memakai simulasi terkontrol.
- `scripts/ui-regressions.cjs`: **40 pemeriksaan lolos**, tanpa exception browser. Lebar viewport 360, 390, 768, dan 1366 px tidak meluber. Memakai server, browser, dan data sementara sendiri.
- `scripts/check-launcher.py`: **lolos** untuk pemakaian ulang port, penguncian folder data pada port lain, restart proses sungguhan, dan isi laporan setelah restart.
- `scripts/check-exports.py`: **lolos menggunakan Word sungguhan**. Laporan normal 2 halaman, multiline/foto 3 halaman, dua kegiatan dengan teks panjang 8 halaman, dan dua kegiatan berparaf 4 halaman. Seluruh piksel pratinjau sama dengan PDF; DOCX yang dirender ulang secara independen menghasilkan piksel yang sama. PDF per tanggal dalam ZIP juga cocok dengan bagian dokumen gabungan dan DOCX individual.
- Dua penyimpanan lokal nyata menghasilkan dua folder versi berbeda. Masing-masing memuat enam dokumen dan manifest; seluruh checksum cocok.
- Paraf tetap proporsional sekitar **2,597 × 1,5 inci**, di tengah kolom kanan dan di atas nama atasan. Empat sudut penanda tampak utuh. Gambar dokumentasi tetap setinggi 3,3 inci.
- Baca ulang DOCX uji dilakukan dengan `legalrabbit-docx`; judul, identitas, bagian laporan, penilaian, dan nama atasan terbaca. Pemeriksaan piksel dan dimensi melengkapi baca ulang isi.
- Server aktif pada `http://localhost:8080`, bind `127.0.0.1`. Pemeriksaan langsung setelah restart menghasilkan pratinjau 2 halaman dan menolak `/../server.py` dengan HTTP 403.
- **96 berkas laporan/aset lama cocok dengan checksum sebelum perubahan.** Tidak ada berkas dalam manifest perlindungan yang diubah atau dihapus.

Bukti tersimpan di [.impeccable/review/audit-implementation-20261107](.impeccable/review/audit-implementation-20261107/), termasuk `results.json`, screenshot desktop/mobile, `export-artifacts/checks.json`, contoh DOCX/PDF, halaman paraf, log render, dan pemeriksaan runtime. Backup kode serta data sebelum pelaksanaan berada di `backups/sebelum-perbaikan-audit-20261107-191947/`; `protected-files.json` mencatat checksum 96 berkas yang dilindungi.

## Batas hasil dan penggunaan

Word pernah berhenti lama pada pemeriksaan sebelum implementasi. Penyebab awalnya belum dapat dipastikan. Versi ini memberi batas waktu, status kesalahan, log tahapan, dan jalur DOCX mandiri; rangkaian ekspor nyata di atas berhasil. Keberhasilan pada laptop ini tidak membuktikan kompatibilitas semua instalasi Office atau ketepatan cetak pada setiap printer.

Pembersihan proses saat timeout hanya berlaku bila PID WINWORD dan waktu mulai dapat dihubungkan ke jendela COM pekerja serta proses tersebut belum ada sebelumnya. Saat identitasnya tidak tersedia, aplikasi membiarkannya untuk pemeriksaan manual. Proses Word pengguna tidak dihentikan berdasarkan pencarian nama proses saja.

Cadangan ZIP proyek memuat data yang telah diterapkan dan tersimpan. Isian editor/profil yang belum diterapkan memakai pemulihan sesi browser atau JSON salinan perubahan. Cache browser yang gagal dan kegagalan disk secara bersamaan membutuhkan halaman tetap terbuka atau salinan unduhan. Pemulihan JSON berisi referensi aset; ZIP proyek diperlukan untuk membawa gambar ke laptop lain.

Pemeriksaan visual dilakukan dalam dua putaran terbatas. Detektor statis masih menandai elemen gambar paraf tanpa `src` saat belum ada unggahan serta batas tabel tanpa inset. Gambar tersebut disembunyikan pada keadaan kosong dan tabel memang memenuhi panel; keduanya diperiksa pada tampilan nyata. Saran dokumentasi warna dari detektor belum dianggap perubahan identitas desain.

Arsip PDF/DOCX lama tidak diimpor menjadi kegiatan terstruktur secara otomatis. Draf browser yang sah dimigrasikan saat alamat/origin lamanya dibuka. Cloud, login, kolaborasi jaringan, penghapusan aset otomatis, dan paket portable belum ditambahkan. Petunjuk operasi dan pemulihan ada di [README.md](README.md).
