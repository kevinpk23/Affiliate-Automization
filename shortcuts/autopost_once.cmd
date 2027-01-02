@echo off
rem Dipanggil Windows Task Scheduler tiap 10 menit.
rem Sinkronkan antrean terbaru dari GitHub lebih dulu agar aman saat bergantian 2 device
rem (PC Margahayu <-> Laptop Kantor), lalu cek dan posting utas yang sudah jatuh tempo.
cd /d "%~dp0.."
if not exist "logs" mkdir "logs"
if not exist ".venv\Scripts\python.exe" (
  echo [%DATE% %TIME%] .venv tidak ditemukan >> "logs\autopost.log"
  exit /b 1
)
git pull --rebase --autostash origin main >> "logs\autopost.log" 2>&1
".venv\Scripts\python.exe" -X utf8 run_scheduler.py --once >> "logs\autopost.log" 2>&1
rem Upload kemajuan antrean ke GitHub bila ada perubahan.
git add threads_queue.json >> "logs\autopost.log" 2>&1
git diff --cached --quiet
if errorlevel 1 (
  git commit -m "chore: perbarui status antrean dari autopost" >> "logs\autopost.log" 2>&1
  git push origin main >> "logs\autopost.log" 2>&1
)
rem Laporan harian Telegram (dibatasi maksimal 1x sehari, 0 token AI).
".venv\Scripts\python.exe" -X utf8 queue_health_check.py --daily-report >> "logs\autopost.log" 2>&1
