# Quick check: which measurements does this PC support?
$ErrorActionPreference = 'SilentlyContinue'
Write-Host "  What this PC can measure:"
$e = Get-CimInstance Win32_PerfFormattedData_PowerMeterCounter_EnergyMeter -Filter "Name='RAPL_Package0_PKG'"
if ($e -and $e.Energy -gt 0) { Write-Host "   [OK] CPU power counter found  -> accurate CPU readings" }
else { Write-Host "   [!]  No CPU power counter (common on AMD / some PCs)  -> CPU power will be ESTIMATED from usage." }
if (Get-CimInstance Win32_Battery) { Write-Host "   [OK] Battery found  -> exact readings while on battery, health report" }
else { Write-Host "   [i]  No battery (desktop PC)  -> treated as always plugged in; battery tab will be empty." }
if (Get-Command nvidia-smi) { Write-Host "   [OK] NVIDIA graphics card found  -> GPU power measured" }
else { Write-Host "   [i]  No NVIDIA card  -> GPU power not counted (integrated graphics are inside the CPU figure)." }
Write-Host "   For best accuracy later: plug the PC into a smart plug / watt meter and use the Calibrate box in the Device tab."
