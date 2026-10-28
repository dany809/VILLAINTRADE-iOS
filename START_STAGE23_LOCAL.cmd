@echo off
setlocal
cd /d "%~dp0"
echo.
echo   VILLAINTRADE - STAGE 23 - SINGLE LOCAL TERMINAL
echo   Launching ONLY on 127.0.0.1:8000
echo.
if not exist ".venv\Scripts\python.exe" (
 echo [ERROR] Python environment not found. Run Setup-Windows.cmd first.
 pause
 exit /b 1
)
if not exist ".env" (
 echo [NOTICE] Local .env is missing. For first-time setup, run:
 echo .venv\Scripts\python.exe setup_security.py
 echo Then configure your local environment. Do not enter wallet secrets in chat.
 pause
 exit /b 1
)
echo Open http://127.0.0.1:8000/login on this Windows computer.
echo Press Ctrl+C in this window to stop the server.
echo.
".venv\Scripts\python.exe" -m uvicorn main:app --host 127.0.0.1 --port 8000
if errorlevel 1 (
 echo.
 echo [ERROR] Startup failed. Review the message above, never bypass auth.
 pause
 exit /b 1
)
endlocal
