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

rem ---- 0. Must run from the extracted folder, not from inside the zip ----
if not exist "%~dp0app\meter.py" (
  echo  [X] Extract the zip first: right-click PowerMeter.zip, choose "Extract All",
  echo      then open the new folder and run INSTALL.bat from there.
  echo.
  pause
  exit /b 1
)
rem Windows marks downloaded files; unblock them so it does not warn on every start
powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-ChildItem -LiteralPath '%~dp0' -Recurse -File | Unblock-File" >nul 2>&1

rem ---- 1. Python: the bundled copy first, else the one installed on the PC ----
set "PY=python"
if exist "runtime\python\python.exe" set "PY=runtime\python\python.exe"
%PY% -c "import sys; sys.exit(0 if sys.version_info>=(3,10) else 1)" >nul 2>&1
if errorlevel 1 (
  echo  Python is not in this folder yet.
  powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\get-python.ps1"
  if exist "runtime\python\python.exe" set "PY=runtime\python\python.exe"
)
%PY% -c "import sys; sys.exit(0 if sys.version_info>=(3,10) else 1)" >nul 2>&1
if errorlevel 1 (
  echo  [X] Python could not be set up. Check the internet connection and run INSTALL.bat again,
  echo      or download the ready file that already has Python inside:
  echo      https://github.com/designibraheem-bot/PowerMeter/releases/latest/download/PowerMeter.zip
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

rem ---- 4b. Settings > Apps entry, so it can be removed like any program (current user only, no admin) ----
set "UKEY=HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\PowerMeter"
reg add "%UKEY%" /v DisplayName /d "Power Meter" /f >nul
reg add "%UKEY%" /v DisplayVersion /d "1.2.0" /f >nul
reg add "%UKEY%" /v Publisher /d "Ibraheem (@ibraheem__designer)" /f >nul
reg add "%UKEY%" /v DisplayIcon /d "shell32.dll,13" /f >nul
reg add "%UKEY%" /v InstallLocation /d "%~dp0" /f >nul
reg add "%UKEY%" /v UninstallString /d "\"%~dp0UNINSTALL.bat\"" /f >nul
reg add "%UKEY%" /v NoModify /t REG_DWORD /d 1 /f >nul
reg add "%UKEY%" /v NoRepair /t REG_DWORD /d 1 /f >nul
echo  [OK] Listed in Windows Settings ^> Apps (uninstall from there, or run UNINSTALL.bat)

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
