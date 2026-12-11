@echo off
chcp 65001 >nul
start "" "http://127.0.0.1:8765"
python "%~dp0app\meter.py"
pause
