@echo off
setlocal
cd /d "%~dp0"
if not exist "%~dp0final_app.py" (
 echo This launcher belongs in the newest integrated VILLAINTRADE release.
 exit /b 2
)
if not exist "%~dp0Start-Final.ps1" (
 echo Current application startup script is missing. Extract the complete updated release.
 exit /b 2
)
if not exist "%~dp0vtcore\research19.py" (
 echo This folder does not contain the integrated Research30 manager. Use the newest complete release.
 exit /b 2
)
echo Research30 collection is controlled by the authenticated current application.
echo This launcher will not start a second standalone observer.
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "$vtPort=8000; if ($env:VT_PORT) { $vtCandidate=0; if ([int]::TryParse($env:VT_PORT,[ref]$vtCandidate) -and $vtCandidate -ge 1024 -and $vtCandidate -le 65535) { $vtPort=$vtCandidate } }; $vtUrl='http://127.0.0.1:'+$vtPort+'/'; try { $r=Invoke-RestMethod -Uri ($vtUrl+'api/final/health') -TimeoutSec 3; if (($r.app -eq 'VILLAINTRADE') -and ($r.research30_integrated -eq $true)) { Start-Process $vtUrl; exit 0 } } catch {}; Write-Host 'No integrated Research30 backend is available on this port. Stop any older backend and start the newest Start-Final.ps1, then open its authenticated Research30 dashboard.'; exit 2"
exit /b %ERRORLEVEL%
