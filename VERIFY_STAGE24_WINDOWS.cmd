@echo off
setlocal
cd /d "%~dp0"
echo Checking VILLAINTRADE Stage 24 and previous stage regressions...
call "%~dp0VERIFY_STAGE23_WINDOWS.cmd" %*
endlocal
