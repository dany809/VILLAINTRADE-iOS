@echo off
setlocal EnableExtensions
cd /d "%~dp0"
echo.
echo =============================================
echo VILLAINTRADE STAGE 16 / OFFLINE VERIFICATION
echo =============================================
if not exist ".venv\Scripts\python.exe" (
  echo [ERROR] Run Setup-Windows.cmd first.
  exit /b 2
)
echo [1/3] Checking installed modules without reading secrets...
".venv\Scripts\python.exe" doctor.py
if errorlevel 1 exit /b 1
echo [2/3] Running local tests (mock tests do not prove Devnet network)...
".venv\Scripts\python.exe" -m pytest -q
if errorlevel 1 exit /b 1
echo [3/3] Checking JavaScript syntax where Node.js is available...
where node >nul 2>nul
if not errorlevel 1 (
  node --check assets\devnet_lab.js
  if errorlevel 1 exit /b 1
) else (
  echo [INFO] Node.js unavailable; syntax check skipped.
)
echo [PASS] Available OFFLINE checks passed. Live Devnet must be verified separately.
exit /b 0
