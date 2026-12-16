@echo off
rem Dipanggil Windows Task Scheduler tiap 10 menit.
rem Memeriksa antrean sekali; hanya memposting utas yang jadwalnya sudah tiba.
cd /d "%~dp0.."
if not exist "logs" mkdir "logs"
if not exist ".venv\Scripts\python.exe" (
  echo [%DATE% %TIME%] .venv tidak ditemukan >> "logs\autopost.log"
  exit /b 1
)
".venv\Scripts\python.exe" -X utf8 run_scheduler.py --once >> "logs\autopost.log" 2>&1
