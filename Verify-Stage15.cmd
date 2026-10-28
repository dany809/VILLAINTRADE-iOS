@echo off
setlocal EnableExtensions
cd /d "%~dp0"
echo.
echo ===========================
echo  VILLAINTRADE / STAGE 15
 echo  LOCAL VERIFICATION ONLY
 echo ===========================
echo.
if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] Python virtual environment not found.
    echo Run Setup-Windows.cmd first, then try again.
    exit /b 2
)
echo [1/3] Installed packages and required files...
".venv\Scripts\python.exe" doctor.py
if errorlevel 1 (
    echo [ERROR] Startup dependencies or files are incomplete.
    exit /b 1
)
echo.
echo [2/3] Offline automated regression tests...
".venv\Scripts\python.exe" -m pytest -q
if errorlevel 1 (
    echo [ERROR] Regression tests failed. Do not assume platform readiness.
    exit /b 1
)
echo.
echo [3/3] Dashboard JavaScript syntax check...
where node >nul 2>nul
if errorlevel 1 (
    echo [INFO] Node.js is not installed. JavaScript syntax check skipped.
) else (
    node --check "assets\stage15_dashboard.js"
    if errorlevel 1 exit /b 1
)
echo.
echo [PASS] All available offline checks passed.
echo [NOTE] This does not verify Phantom, real Devnet broadcasts, external APIs, or profitability.
echo [NOTE] No accounts or wallets were accessed and no live trading started.
exit /b 0
