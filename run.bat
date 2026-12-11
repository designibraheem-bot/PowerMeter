@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem ---- Python: the bundled copy first, else the one installed on the PC ----
set "PY=python"
if exist "runtime\python\python.exe" set "PY=runtime\python\python.exe"
start "" "http://127.0.0.1:8765"
%PY% "%~dp0app\meter.py"
pause
