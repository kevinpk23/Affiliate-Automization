@echo off
rem Sinkronkan draf 'Disetujui' + unduh otomatis gambar dari link Google Drive di Google Sheet.
rem Contoh pakai: shortcuts\sync_sheet_drive.cmd --tab "Batch 7"
cd /d "%~dp0.."
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -X utf8 sync_sheet_to_queue.py %*
) else (
  python -X utf8 sync_sheet_to_queue.py %*
)
pause
