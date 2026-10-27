@echo off
setlocal EnableExtensions
cd /d "%~dp0"
echo =====================================================
echo VILLAINTRADE STAGE 18 - LOCAL OFFLINE VERIFICATION
echo =====================================================
if not exist ".venv\Scripts\python.exe" (
 echo [ERROR] Run Setup-Windows.cmd first.
 exit /b 2
)
echo [1/3] Checking installation prerequisites...
".venv\Scripts\python.exe" doctor.py
if errorlevel 1 exit /b 1
echo [2/3] Running offline regression tests...
".venv\Scripts\python.exe" -m pytest -q
if errorlevel 1 exit /b 1
echo [3/3] Checking Stage 18 JavaScript syntax (optional Node.js)...
where node >nul 2>nul
if errorlevel 1 (
 echo [INFO] Node.js missing; JS parsing skipped on this Windows PC.
) else (
 node --check assets\stage18_ui.js
 if errorlevel 1 exit /b 1
 node --check assets\agent_command_center.js
 if errorlevel 1 exit /b 1
)
echo [PASS] Offline checks passed. This does NOT verify blockchain or third-party services.
exit /b 0
