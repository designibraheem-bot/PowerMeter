@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
title Power Meter - Uninstall
echo.
echo  ==============================================
echo    Power Meter  -  uninstall
echo  ==============================================
echo.
set /p "OK=  Remove Power Meter from this PC? (y/N): "
if /i not "%OK%"=="y" ( echo  Nothing changed. & pause & exit /b 0 )

rem ---- 1. Stop the meter (the launcher sees the stop flag and exits too) ----
set "PY=python"
if exist "runtime\python\python.exe" set "PY=runtime\python\python.exe"
set "PORT="
for /f %%p in ('%PY% -c "import json;print(json.load(open('config.json',encoding='utf-8-sig'))['port'])" 2^>nul') do set "PORT=%%p"
if not defined PORT set "PORT=8765"
powershell -NoProfile -Command "try{Invoke-RestMethod -Method Post -TimeoutSec 3 http://127.0.0.1:%PORT%/api/shutdown | Out-Null; ' [OK] Meter stopped.'}catch{' [i]  Meter was not running.'}"
timeout /t 2 >nul

rem ---- 2. Start with Windows, desktop shortcuts, Settings entry ----
powershell -NoProfile -Command "$s=Join-Path ([Environment]::GetFolderPath('Startup')) 'PowerMeter.lnk'; if(Test-Path $s){Remove-Item $s}; $d=[Environment]::GetFolderPath('Desktop'); foreach($n in 'Power Meter.lnk','Power Meter Dashboard.url'){ $f=Join-Path $d $n; if(Test-Path $f){Remove-Item $f} }"
reg delete "HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\PowerMeter" /f >nul 2>&1
echo  [OK] Removed from Windows startup, Desktop and Settings ^> Apps.

rem ---- 3. Your data (kept unless you say so) ----
echo.
set "DEL="
set /p "DEL=  Also delete your recorded data and settings (data folder, config.json)? (y/N): "
if /i "%DEL%"=="y" (
  rmdir /s /q "%~dp0data" 2>nul
  del /q "%~dp0config.json" 2>nul
  echo  [OK] Data deleted.
) else (
  echo  [i]  Data kept in: %~dp0data
)
echo.
echo  Done. You can now delete this folder:  %~dp0
echo.
pause
