@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
 echo Run Setup-Windows.cmd before verifying.
 pause
 exit /b 1
)
".venv\Scripts\python.exe" -m pytest -q
if errorlevel 1 (
 echo.
 echo [ERROR] Tests failed. Do not treat this build as verified on this PC.
 pause
 exit /b 1
)
echo.
echo [OK] Offline Python regression tests passed.
echo Live Windows startup and provider connectivity require separate verification.
pause
endlocal
