# Rotasi pada Pemisah PDF WFA

Implementasi: 4 November 2026, `pemisah_pdf_wfa.py`.

## Hasil analisis

Launcher `Buka_Pemisah_PDF.bat` menjalankan aplikasi Tkinter. PDFium (`pypdfium2` 5.9.0 yang terpasang) membaca, merender, mengimpor, dan menyimpan halaman. Sebelumnya, tombol Cek hanya membuka halaman pertama setiap bagian; tidak ada navigasi halaman, rotasi, atau penyimpanan salinan PDF utuh.

Rotasi memakai pustaka yang sudah terpasang. Tidak ada dependensi tambahan. Rotasi disimpan sebagai tambahan terhadap orientasi asli masing-masing halaman, sehingga PDF dengan orientasi campuran tetap diproses dengan benar. Pratinjau tidak mengubah PDF sumber; ekspor mengubah atribut rotasi halaman tanpa merasterkan teks menjadi gambar.

## Cara pakai

1. Jalankan `Buka_Pemisah_PDF.bat`, lalu pilih PDF.
2. Pilih halaman melalui Cek, Sebelumnya, atau Berikutnya.
3. Pada toolbar bawah, pilih **Halaman ini** atau **Semua halaman**.
4. Klik **Kiri 90°** atau **Kanan 90°**. Klik berulang untuk 180°/270°. **Reset** mengembalikan orientasi sumber sesuai cakupan pilihan.
5. Pilih **Simpan salinan PDF...** untuk menyimpan seluruh PDF, atau **PROSES & PISAHKAN PDF** untuk menyimpan bagian-bagian dengan rotasi yang sama.

Rotasi tetap ada saat daftar bagian dianalisis ulang untuk PDF yang sama. Mengganti PDF atau menutup aplikasi meminta konfirmasi bila masih ada rotasi. Rotasi dalam sesi tidak otomatis dipulihkan setelah aplikasi ditutup; simpan hasil terlebih dahulu.

## Perlindungan dan alur simpan

- Simpan salinan dan pemisahan menolak tujuan yang sama dengan PDF sumber, termasuk alias berkas yang terdeteksi sebagai sumber yang sama.
- Penulisan memakai berkas sementara di folder tujuan, kemudian penggantian atomik. Kegagalan penulisan mempertahankan berkas hasil sebelumnya dan membersihkan berkas sementara.
- Nama kosong, karakter pemisah direktori/nama tidak valid, serta nama hasil berulang ditolak sebelum pemisahan.
- Worker menerima salinan daftar halaman, nama hasil, dan rotasi dari thread UI. Perubahan isian setelah mulai tidak mengubah pekerjaan yang sedang berjalan.
- Akses PDFium memakai lock karena pustaka tidak mendukung pemanggilan bersamaan antarthread. Kontrol PDF dinonaktifkan selama pemisahan; pemrosesan selesai/gagal memulihkan kontrol.
- Simpan salinan memakai dialog Save As. Pemisahan tetap mengikuti perilaku lama: berkas hasil yang sudah ada di folder tujuan dapat diganti; gunakan folder baru jika ingin mempertahankannya.

## Verifikasi

Perintah:

```powershell
rtk proxy python -m py_compile pemisah_pdf_wfa.py scripts/check-pdf-rotation.py
rtk proxy python scripts/check-pdf-rotation.py
```

Hasil: **135 pemeriksaan lulus**. Uji mencakup kontrol UI, rotasi kiri/kanan/360°, reset per halaman/semua halaman, regenerasi bagian tanpa kehilangan rotasi, batal simpan/ganti PDF, perlindungan sumber, serta pemulihan setelah kegagalan simpan dan pemisahan sebagian.

PDF uji dengan lima halaman dan rotasi awal 0°/90°/180°/270°/90° dipisah menjadi 2 + 2 + 1 halaman. Rotasi, teks, dan piksel hasil dibandingkan dengan render sumber yang diberi rotasi yang sama. PDF asli `JULI-AGUSTUS 2026.pdf` juga diuji simpan salinan seluruh 20 halaman: seluruh rotasi, teks, dan piksel cocok. Hash SHA-256 kedua sumber tidak berubah.

Tampilan diperiksa pada 900×680 dan ukuran minimum 800×600. Bukti tersedia di `.impeccable/review/pdf-rotation/checks.json`, `desktop-900x680.png`, `minimum-800x600.png`, PDF salinan, dan folder `split-mixed`.

Cadangan sebelum perubahan: `backups/sebelum-rotasi-pdf-20261104-095821/pemisah_pdf_wfa.py`.

Rujukan API: [pypdfium2 Python API](https://pypdfium2.readthedocs.io/en/stable/python_api.html), diperiksa melalui Context7 serta API pustaka yang terpasang. Detektor desain hanya memberi dua advisory warna biru/hijau yang sudah ada pada aplikasi desktop; palet desktop dipertahankan.

## Koreksi pratinjau terpotong

Laporan pengguna: sisi kiri/kanan terlihat terpotong setelah rotasi, termasuk pada PDF hasil simpan. Penyebab yang berhasil direproduksi pada pratinjau adalah batas minimum render 120×80 piksel. Ketika panel dipersempit menjadi 66×90 piksel, gambar rotasi masih berukuran 120×78 piksel sehingga Tkinter memotong kedua sisinya. Pemeriksaan sebelumnya hanya mengecek panel tersedia dan hasil render/ekspor cocok, belum memastikan gambar benar-benar muat pada panel sempit.

Perbaikan: ukuran render mengikuti area panel aktual tanpa minimum 120×80. Setelah render, thumbnail seluruh halaman dipaskan lagi ke area tersebut untuk mengatasi pembulatan piksel PDFium. Rasio halaman tetap terjaga. Logika ekspor tidak diubah karena pemotongan hasil simpan belum terkonfirmasi pada berkas yang diperiksa.

Verifikasi tambahan:

```powershell
rtk proxy python scripts/check-pdf-rotation-fit.py
```

**202 pemeriksaan tambahan lulus**, termasuk empat rotasi pada panel sempit dan seluruh 47 halaman dari `JULI-AGUSTUS 2026.pdf` serta `Oktober WFA 2026/ILHAM WFA OKTOBER 2026.pdf`. Untuk hasil salinan pada 0°/90°/180°/270°, pembanding dibuat dari render sumber tanpa rotasi lalu diputar melalui Pillow; seluruh ukuran dan piksel cocok. Pembanding ini terpisah dari opsi rotasi PDFium yang dipakai ekspor. Hash kedua sumber tetap sama. Sembilan hasil pemisahan terbaru dalam `Oktober WFA 2026/LENGKAP Oktober` juga diperiksa baca-saja: seluruh 27 halaman cocok dengan halaman sumbernya tanpa selisih piksel pada skala 0,4.

Suite sebelumnya tetap lulus 135 pemeriksaan. Bukti tambahan: `.impeccable/review/pdf-rotation-fit/checks.json`, `narrow-panel.png`, `normal-panel.png`, dan salinan PDF untuk keempat rotasi. Cadangan sebelum koreksi: `backups/sebelum-koreksi-preview-rotasi-20261104-101545`.

Status laporan PDF hasil simpan: pengguna menyebut kiri/kanan terpotong tetapi belum memberi nama/lokasi PDF terkait. Hasil uji di atas tidak menunjukkan isi hilang; perlu berkas yang sama untuk menetapkan penyebab kasus tersebut.
