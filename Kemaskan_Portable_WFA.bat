@echo off
setlocal EnableExtensions
title Pengemas Portable Laporan WFA - Bawaslu Tojo Una-Una
cd /d "%~dp0"

if /i "%~1"=="--help" goto :usage
if /i "%~1"=="-h" goto :usage
if /i "%~1"=="/?" goto :usage

set "MODE="
set "INTERACTIVE=1"
if /i "%~1"=="--standard" (
    set "MODE=1"
    set "INTERACTIVE=0"
) else if /i "%~1"=="--full" (
    set "MODE=2"
    set "INTERACTIVE=0"
) else if /i "%~1"=="--quick" (
    set "MODE=3"
    set "INTERACTIVE=0"
) else if /i "%~1"=="--repack" (
    set "MODE=4"
    set "INTERACTIVE=0"
) else if not "%~1"=="" (
    echo [GAGAL] Opsi tidak dikenal: %~1
    echo.
    goto :usage_error
)

python --version >nul 2>nul
if errorlevel 1 (
    echo [GAGAL] Python tidak ditemukan atau belum aktif di PATH.
    echo Pasang Python 3.11 atau lebih baru x64 dengan opsi "Add Python to PATH".
    if "%INTERACTIVE%"=="1" pause
    exit /b 1
)

if "%INTERACTIVE%"=="0" goto :dispatch

:menu
echo.
echo ============================================================
echo   KEMASKAN PORTABLE - LAPORAN WFA ^& DOKUMEN LEMBUR
echo ============================================================
echo   [1] Build + Uji Bridge ^& Ekspor EXE  (Disarankan - tanpa popup UI)
echo   [2] Build + Uji Penuh Termasuk UI    (Munculkan jendela uji ^& dialog Save)
echo   [3] Build + Kemas ZIP Cepat          (Lewati semua pengujian)
echo   [4] Kemas Ulang ZIP Cepat            (Pakai EXE build terakhir)
echo   [0] Batal
echo ============================================================
set "MODE="
set /p "MODE=Pilih nomor (1/2/3/4/0): "

:dispatch
if "%MODE%"=="1" goto :mode_standard
if "%MODE%"=="2" goto :mode_full
if "%MODE%"=="3" goto :mode_quick
if "%MODE%"=="4" goto :mode_repack
if "%MODE%"=="0" goto :cancelled
if "%INTERACTIVE%"=="1" (
    echo Pilihan tidak valid. Silakan masukkan angka 1, 2, 3, 4, atau 0.
    goto :menu
)
goto :usage_error

:mode_standard
echo.
echo [1/4] Membekukan aplikasi desktop Windows x64 ^(PyInstaller^)...
python scripts\build-portable.py
if errorlevel 1 goto :failed

echo.
echo [2/4] Memeriksa batas unduhan native WebView2...
python scripts\check-portable-bridge.py
if errorlevel 1 goto :failed

echo.
echo [3/4] Memeriksa kesesuaian render Word ^& PDF langsung dari EXE...
python scripts\check-frozen-exports.py
if errorlevel 1 goto :failed

echo.
echo [4/4] Mengemas folder rilis ^& arsip ZIP ke dist\...
python scripts\package-portable.py --skip-ui-acceptance
if errorlevel 1 goto :failed
goto :done

:mode_full
echo.
echo [1/5] Membekukan aplikasi desktop Windows x64 ^(PyInstaller^)...
python scripts\build-portable.py
if errorlevel 1 goto :failed

echo.
echo [2/5] Memeriksa batas unduhan native WebView2...
python scripts\check-portable-bridge.py
if errorlevel 1 goto :failed

where node >nul 2>nul
if errorlevel 1 (
    echo [GAGAL] Node.js diperlukan untuk uji acceptance Playwright pada mode [2].
    echo Gunakan opsi [1] atau [3] bila tidak memakai uji UI desktop.
    goto :failed
)

echo.
echo [3/5] Menjalankan uji acceptance EXE portable...
echo CATATAN: Jendela uji dan dialog Save As akan tampil otomatis. Jangan diklik atau ditutup manual!
node scripts\check-portable.cjs
if errorlevel 1 goto :failed

echo.
echo [4/5] Memeriksa kesesuaian render Word ^& PDF dari EXE...
python scripts\check-frozen-exports.py
if errorlevel 1 goto :failed

echo.
echo [5/5] Mengemas folder rilis ^& arsip ZIP ke dist\...
python scripts\package-portable.py
if errorlevel 1 goto :failed
goto :done

:mode_quick
echo.
echo [1/2] Membekukan aplikasi desktop Windows x64 ^(PyInstaller^)...
python scripts\build-portable.py
if errorlevel 1 goto :failed

echo.
echo [2/2] Mengemas folder rilis ^& arsip ZIP cepat ^(--skip-checks^)...
python scripts\package-portable.py --skip-checks
if errorlevel 1 goto :failed
goto :done

:mode_repack
if not exist ".build\last-portable-build.json" (
    echo [GAGAL] Belum ditemukan hasil build sebelumnya di .build\last-portable-build.json.
    echo Jalankan opsi [1], [2], atau [3] terlebih dahulu.
    goto :failed
)
echo.
echo [1/1] Mengemas ulang folder rilis ^& ZIP dari build terakhir...
python scripts\package-portable.py --skip-checks
if errorlevel 1 goto :failed
goto :done

:done
echo.
echo ============================================================
echo   SELESAI! Paket portable dan berkas ZIP siap di folder dist\
echo ============================================================
if "%INTERACTIVE%"=="1" (
    start "" explorer "%~dp0dist"
    pause
)
exit /b 0

:cancelled
echo Proses dibatalkan oleh pengguna.
exit /b 0

:failed
echo.
echo [GAGAL] Pengemasan berhenti karena langkah sebelumnya mengalami error.
if "%INTERACTIVE%"=="1" pause
exit /b 1

:usage
echo Pengemas Portable Laporan WFA ^& Dokumen Lembur
echo.
echo Pemakaian:
echo   Kemaskan_Portable_WFA.bat              Menu interaktif ^(klik ganda^)
echo   Kemaskan_Portable_WFA.bat --standard   Build + uji bridge ^& ekspor EXE + kemas ZIP
echo   Kemaskan_Portable_WFA.bat --full       Build + uji penuh termasuk jendela UI + kemas ZIP
echo   Kemaskan_Portable_WFA.bat --quick      Build + kemas ZIP cepat ^(--skip-checks^)
echo   Kemaskan_Portable_WFA.bat --repack     Kemas ulang ZIP dari build terakhir
echo   Kemaskan_Portable_WFA.bat --help       Tampilkan bantuan ini
exit /b 0

:usage_error
call :usage
exit /b 1
