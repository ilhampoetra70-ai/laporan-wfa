# Panduan Code Signing Windows (`Laporan WFA.exe`)

Workflow rilis [release.yml](../.github/workflows/release.yml) dan skrip [rilis_versi.py](rilis_versi.py) sudah menyediakan *hook* **Authenticode Code Signing (SHA-256 + RFC 3161 Timestamp)** secara opsional.

Jika sertifikat belum diatur, proses build tetap berjalan normal tanpa error (status `"signed": false` di `release-info.json`). Begitu sertifikat diatur di GitHub Secrets, setiap rilis tag `v*.*.*` otomatis menandatangani `Laporan WFA.exe` sebelum dikemas ke ZIP dan dihitung checksum SHA-256-nya.

---

## Opsi 1 — Sertifikat `.pfx` via GitHub Secrets (OV / EV / Internal)

1. Ubah berkas sertifikat `.pfx` menjadi teks Base64 di PowerShell:
   ```powershell
   [Convert]::ToBase64String([IO.File]::ReadAllBytes("C:\path\ke\sertifikat.pfx")) | Set-Clipboard
   ```
2. Buka repositori GitHub Anda → **Settings → Secrets and variables → Actions**:
   - **Repository secrets**:
     - `CODESIGN_PFX_BASE64`: tempel hasil Base64 di atas.
     - `CODESIGN_PFX_PASSWORD`: kata sandi `.pfx` (kosongkan jika tidak memakai password).
     - `CODESIGN_TIMESTAMP_URL` *(opsional)*: default `http://timestamp.digicert.com`.
   - **Repository variables** *(opsional)*:
     - `CODESIGN_REQUIRED`: isi `1` jika ingin build gagal otomatis apabila sertifikat tidak tersedia.
3. Push tag rilis baru (`vX.Y.Z`). GitHub Actions akan otomatis menandatangani `Laporan WFA.exe` memakai `signtool.exe` dari Windows SDK bawaan runner `windows-latest`, lalu menghapus berkas `.pfx` sementara segera setelah selesai.

### Penggunaan Lokal
Untuk menandatangani build lokal di komputer Anda:
```powershell
$env:CODESIGN_PFX_PATH = "C:\path\ke\sertifikat.pfx"
$env:CODESIGN_PFX_PASSWORD = "password-anda"
python packaging/rilis_versi.py --skip-tests --no-install
```

---

## Opsi 2 — SignPath Foundation (Gratis untuk Open-Source)

Jika repositori tetap publik (*open-source*), Anda dapat mengajukan sertifikat gratis di [signpath.org](https://signpath.org/):
1. Daftarkan organisasi & repositori GitHub di SignPath Foundation.
2. Setelah disetujui, tambahkan secret `SIGNPATH_API_TOKEN` dan ikuti panduan aksi resmi `signpath/github-action-submit-signing-request` di `.github/workflows/release.yml` untuk menandatangani artefak `Laporan WFA.exe` atau `Laporan-WFA-Portable-*.zip`.

---

## Opsi 3 — Microsoft Trusted Signing (Azure)

Untuk organisasi/developer yang menggunakan **Microsoft Trusted Signing (Azure)**:
- Pasang aksi resmi `azure/trusted-signing-action` pada `.github/workflows/release.yml` (dengan OIDC `azure/login`) setelah tahap build PyInstaller.

---

## Verifikasi Tanda Tangan di Windows

Setelah mengunduh rilis yang sudah ditandatangani, jalankan di PowerShell:
```powershell
Get-AuthenticodeSignature ".\Laporan WFA.exe" | Format-List Status, SignerCertificate, TimeStamperCertificate
```
Status `Valid` menandakan tanda tangan digital dan *timestamp* valid.
