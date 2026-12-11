@echo off
chcp 65001 >nul
cd /d "%~dp0"
for /f %%p in ('python -c "import json;print(json.load(open(r'%~dp0config.json',encoding='utf-8-sig'))['port'])"') do set "PORT=%%p"
if not defined PORT set "PORT=8765"
powershell -NoProfile -Command "try{Invoke-RestMethod -Method Post -TimeoutSec 3 http://127.0.0.1:%PORT%/api/shutdown | Out-Null; 'Power Meter stopped.'}catch{'Power Meter was not running.'}"
timeout /t 3 >nul
