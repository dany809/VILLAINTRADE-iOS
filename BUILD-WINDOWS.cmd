@echo off
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\Build-Windows.ps1" %*
if errorlevel 1 (
  echo Windows build failed. No installable build has been verified.
  pause
  exit /b 1
)
echo Review the installer and verification report in apps\desktop\dist.
pause
