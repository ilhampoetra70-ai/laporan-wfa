@echo off
setlocal EnableExtensions
title Rilis Versi - Laporan WFA
cd /d "%~dp0"

python --version >nul 2>nul
if errorlevel 1 (
    echo [GAGAL] Python tidak ditemukan di PATH.
    pause
    exit /b 1
)

if not "%~1"=="" (
    python packaging\rilis_versi.py %*
    exit /b %errorlevel%
)

:menu
echo.
echo ============================================================
echo   RILIS VERSI LAPORAN WFA (SemVer + Build + Manifest)
echo ============================================================
echo   [1] Rilis PATCH  (X.Y.Z+1) - build paket & latest.json
echo   [2] Rilis MINOR  (X.Y+1.0) - build paket & latest.json
echo   [3] Rilis MAJOR  (X+1.0.0) - build paket & latest.json
echo   [4] Build Versi Saat Ini (tanpa bump versi)
echo   [5] Rilis PATCH + Git Commit, Tag & Push ke GitHub
echo   [0] Batal
echo ============================================================
set "CHOICE="
set /p "CHOICE=Pilih nomor (1/2/3/4/5/0): "

if "%CHOICE%"=="1" (
    python packaging\rilis_versi.py --bump patch
) else if "%CHOICE%"=="2" (
    python packaging\rilis_versi.py --bump minor
) else if "%CHOICE%"=="3" (
    python packaging\rilis_versi.py --bump major
) else if "%CHOICE%"=="4" (
    python packaging\rilis_versi.py
) else if "%CHOICE%"=="5" (
    python packaging\rilis_versi.py --bump patch --publish
) else if "%CHOICE%"=="0" (
    exit /b 0
) else (
    echo Pilihan tidak valid.
    goto :menu
)

if errorlevel 1 (
    echo.
    echo [GAGAL] Proses rilis mengalami kesalahan.
    pause
    exit /b 1
)

echo.
echo [SELESAI] Artefak rilis tersedia di folder dist\
pause
exit /b 0
