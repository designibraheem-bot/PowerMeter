@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem ---- Python: the bundled copy first, else the one installed on the PC ----
set "PY=python"
if exist "runtime\python\python.exe" set "PY=runtime\python\python.exe"
for /f %%p in ('%PY% -c "import json;print(json.load(open('config.json',encoding='utf-8-sig'))['port'])"') do set "PORT=%%p"
if not defined PORT set "PORT=8765"
powershell -NoProfile -Command "try{Invoke-RestMethod -Method Post -TimeoutSec 3 http://127.0.0.1:%PORT%/api/shutdown | Out-Null; 'Power Meter stopped.'}catch{'Power Meter was not running.'}"
timeout /t 3 >nul
