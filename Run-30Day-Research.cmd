@echo off
setlocal
cd /d "%~dp0"
echo [VILLAINTRADE] Research30 reliability patch - READ ONLY (no wallets or orders)
if not exist ".venv\Scripts\python.exe" (
 echo Project virtual environment missing. Please install dependencies first.
 pause
 exit /b 1
)
if "%LOCALAPPDATA%"=="" (
 echo LOCALAPPDATA not available. Aborting to avoid writing SQLite into OneDrive.
 pause
 exit /b 1
)
set "VT_DB_DIR=%LOCALAPPDATA%\VILLAINTRADE\Research30"
set "VT_DB=%VT_DB_DIR%\study.sqlite"
set "VT_HTML=%~dp0research30\local_data\report.html"
if not exist "%VT_DB_DIR%" mkdir "%VT_DB_DIR%"
if not exist "%VT_DB%" (
 echo Safe local database missing: "%VT_DB%"
 echo Run the Research30 patch installer first. The original study must not be reset.
 pause
 exit /b 1
)
".venv\Scripts\python.exe" -m research30.cli --db "%VT_DB%" --html "%VT_HTML%" doctor
if errorlevel 1 (pause & exit /b 1)
".venv\Scripts\python.exe" -m research30.cli --db "%VT_DB%" --html "%VT_HTML%" run --minutes 15
if errorlevel 1 echo Research collector stopped unexpectedly. Please review health.json.
pause
