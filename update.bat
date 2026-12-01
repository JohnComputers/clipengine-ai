@echo off
setlocal
cd /d "%~dp0"
call stop.bat
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File "%~dp0scripts\install.ps1"
if errorlevel 1 (pause & exit /b 1)
call start.bat
