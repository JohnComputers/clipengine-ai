@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  call install.bat
  exit /b
)
".venv\Scripts\python.exe" -m backend.launch start
if errorlevel 1 pause
