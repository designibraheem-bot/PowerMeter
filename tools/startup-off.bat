@echo off
chcp 65001 >nul
powershell -NoProfile -Command "$lnk=Join-Path ([Environment]::GetFolderPath('Startup')) 'PowerMeter.lnk'; if (Test-Path $lnk) { Remove-Item $lnk; Write-Host ' [OK] Removed from Windows startup.' } else { Write-Host ' Was not enabled.' }"
pause
