@echo off
setlocal EnableExtensions
cd /d "%~dp0"
echo.
echo ==========================================================
echo VILLAINTRADE STAGE 17 - LOCAL INSTALLATION VERIFICATION
echo ==========================================================
if not exist ".venv\Scripts\python.exe" (
 echo [ERROR] Setup-Windows.cmd has not finished. Run it first.
 exit /b 2
)
echo [1/3] Checking local prerequisites and all project files...
".venv\Scripts\python.exe" doctor.py
if errorlevel 1 exit /b 1
echo [2/3] Running non-network Python regression tests...
".venv\Scripts\python.exe" -m pytest -q
if errorlevel 1 exit /b 1
echo [3/3] Checking JavaScript syntax, if Node.js is installed...
where node >nul 2>nul
if errorlevel 1 (
 echo [INFO] Node.js not installed. Embedded JavaScript parsing was tested in release environment.
) else (
 node --check assets\agent_command_center.js
 if errorlevel 1 exit /b 1
 node --check assets\devnet_lab.js
 if errorlevel 1 exit /b 1
)
echo.
echo [PASS] Offline code checks completed. This is NOT proof of real Devnet execution.
echo Open http://127.0.0.1:8000/login and use AI Agents - Run System Check.
exit /b 0
