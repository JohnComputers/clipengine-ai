@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File "%~dp0scripts\install.ps1"
if errorlevel 1 (pause & exit /b 1)
call "%~dp0start.bat"
