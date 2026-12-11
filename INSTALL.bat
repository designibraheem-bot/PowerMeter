@echo off
setlocal enabledelayedexpansion
chcp 65001 >nul
cd /d "%~dp0"
title Power Meter - Install
echo.
echo  ==============================================
echo    Power Meter  -  one-time setup
echo  ==============================================
echo.

rem ---- 1. Python: the bundled copy first, else the one installed on the PC ----
set "PY=python"
if exist "runtime\python\python.exe" set "PY=runtime\python\python.exe"
%PY% -c "import sys; sys.exit(0 if sys.version_info>=(3,10) else 1)" >nul 2>&1
if errorlevel 1 (
  echo  [X] Python was not found: the "runtime" folder is missing.
  echo.
  echo      Download PowerMeter.zip again, right-click it, choose "Extract All",
  echo      and run INSTALL.bat from the extracted folder, not from inside the zip.
  echo.
  echo      Or install Python 3.10+ from https://www.python.org/downloads/
  echo      and TICK "Add python.exe to PATH".
  echo.
  pause
  exit /b 1
)
for /f "delims=" %%v in ('%PY% --version') do echo  [OK] %%v

rem ---- 2. What does this PC support? ----
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\check.ps1"
echo.

rem ---- 3. Price + currency  (silent mode:  INSTALL.bat 0.6 USD y ) ----
set "SILENT="
if not "%~1"=="" ( set "SILENT=1" & set "PRICE=%~1" & set "CUR=%~2" & set "AUTO=%~3" )
:askprice
if not defined SILENT (
  set "PRICE="
  set /p "PRICE=  Price of 1 kWh on your bill (number, e.g. 0.6): "
)
!PY! "%~dp0tools\setup_config.py" price "!PRICE!" >nul 2>&1
if errorlevel 1 (
  echo  Please type a number like 0.6
  if defined SILENT ( pause & exit /b 1 )
  goto askprice
)
if not defined SILENT (
  set "CUR="
  set /p "CUR=  Currency name or symbol (e.g. SAR, USD, JOD, NIS): "
)
if not defined CUR set "CUR=$"
!PY! "%~dp0tools\setup_config.py" save "!PRICE!" "!CUR!"
if errorlevel 1 ( echo  [X] Could not write config.json & pause & exit /b 1 )
echo  [OK] config.json saved  (you can edit it any time)

rem ---- 4. Shortcuts on the Desktop ----
powershell -NoProfile -ExecutionPolicy Bypass -Command "$d=[Environment]::GetFolderPath('Desktop'); $w=New-Object -ComObject WScript.Shell; $s=$w.CreateShortcut((Join-Path $d 'Power Meter.lnk')); $s.TargetPath=(Join-Path '%~dp0' 'run-hidden.vbs'); $s.WorkingDirectory='%~dp0'; $s.IconLocation='shell32.dll,13'; $s.Description='Start the Power Meter'; $s.Save()"
for /f %%p in ('%PY% -c "import json;print(json.load(open('config.json',encoding='utf-8-sig'))['port'])"') do set "PORT=%%p"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$d=[Environment]::GetFolderPath('Desktop'); Set-Content -Path (Join-Path $d 'Power Meter Dashboard.url') -Value \"[InternetShortcut]`r`nURL=http://127.0.0.1:!PORT!\""
echo  [OK] Desktop shortcuts: "Power Meter" (start) and "Power Meter Dashboard" (open page)

rem ---- 5. Start with Windows? ----
echo.
if not defined SILENT (
  set "AUTO=y"
  set /p "AUTO=  Start the meter automatically when Windows starts? (Y/n, Enter = yes): "
)
if /i not "!AUTO!"=="n" ( call "%~dp0tools\startup-on.bat" /silent )

rem ---- 6. Start now ----
echo.
echo  Starting the meter...
wscript "%~dp0run-hidden.vbs"
set /a tries=0
:wait
set /a tries+=1
powershell -NoProfile -Command "try{(Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 http://127.0.0.1:!PORT!/api/state).StatusCode}catch{exit 1}" >nul 2>&1
if errorlevel 1 (
  if !tries! lss 15 ( timeout /t 2 >nul & goto wait )
  echo  [X] The meter did not start. Run  run.bat  to see the error message.
  pause
  exit /b 1
)
echo  [OK] Running.  A number appears next to the clock (if you do not see it, click the small up-arrow in the taskbar).
start "" "http://127.0.0.1:!PORT!"
echo.
echo  Read START-HERE.html for the full guide.
echo.
echo  Made by Ibraheem  -  follow on Instagram: @ibraheem__designer
echo  https://www.instagram.com/ibraheem__designer/
echo.
pause
