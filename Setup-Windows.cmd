@echo off
setlocal
cd /d "%~dp0"
echo VILLAINTRADE Stage 18 - local setup, no trading enabled.
echo Creating isolated Python 3.12 environment...
py -3.12 -m venv .venv
if errorlevel 1 goto :failure
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements-devnet.txt
if errorlevel 1 goto :failure
".venv\Scripts\python.exe" doctor.py
if errorlevel 1 goto :failure
echo.
echo Setup dependencies checked. No server or live trading was started.
echo For offline regression checks: Verify-Stage18.cmd
echo Next: ".venv\Scripts\python.exe" setup_security.py
echo Then: ".venv\Scripts\python.exe" -m uvicorn main:app --host 127.0.0.1 --port 8000
echo Login on the SAME computer: http://127.0.0.1:8000/login
echo Keep API secrets and 2FA seeds private; never send these files.
pause
exit /b 0
:failure
echo SETUP INCOMPLETE. Review the messages above; no trading was started.
pause
exit /b 1
