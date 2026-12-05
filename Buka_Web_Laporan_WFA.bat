@echo off
title Server Laporan Kinerja WFA Bawaslu
cd /d "%~dp0"
echo Memulai Server Laporan Kinerja WFA...
where python >nul 2>nul
if errorlevel 1 (
    echo Python belum tersedia. Pasang Python 3.11 atau lebih baru dengan pilihan Add Python to PATH.
    pause
    exit /b 1
)
python scripts\start-web.py
pause
