@echo off
chcp 65001 >nul
cd /d "%~dp0.."

if not exist ".venv\Scripts\python.exe" (
  echo Python di folder .venv tidak ditemukan.
  echo Jalankan dulu: python -m venv .venv
  pause
  exit /b 1
)

".venv\Scripts\python.exe" -X utf8 prepare_images.py --batch-prefix b4-
echo.
echo Selesai. Masukkan gambar ke folder images\b4-... lalu jalankan shortcut ini lagi.
pause
