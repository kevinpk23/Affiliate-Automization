@echo off
rem Buka browser terpisah Chrome AI Assist (profil .threads-profile, port CDP 9222).
cd /d "%~dp0.."
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -X utf8 chrome_ai_assist.py %*
) else (
  python -X utf8 chrome_ai_assist.py %*
)
