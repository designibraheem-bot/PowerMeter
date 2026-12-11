# Downloads the official small Python (embeddable) from python.org into runtime\python.
# INSTALL.bat calls this only when the folder has no Python, e.g. when someone
# downloaded the source with GitHub's green "Code" button instead of PowerMeter.zip.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$ver = '3.12.10'
$sha = '4ACBED6DD1C744B0376E3B1CF57CE906F9DC9E95E68824584C8099A63025A3C3'   # same as tools\build_release.py
$url = "https://www.python.org/ftp/python/$ver/python-$ver-embed-amd64.zip"
$root = Split-Path $PSScriptRoot -Parent
$dest = Join-Path $root 'runtime\python'
$tmp = Join-Path $env:TEMP "powermeter-python-$ver.zip"
try {
  [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
  Write-Host "  Downloading the official Python $ver from python.org (11 MB)..."
  Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $tmp
  if ((Get-FileHash $tmp -Algorithm SHA256).Hash -ne $sha) {
    Remove-Item $tmp -Force
    Write-Host '  [X] The download did not pass the safety check, so it was deleted.'
    exit 1
  }
  New-Item -ItemType Directory -Force $dest | Out-Null
  Expand-Archive -LiteralPath $tmp -DestinationPath $dest -Force
  Remove-Item $tmp -Force
  Write-Host '  [OK] Python is ready inside the program folder.'
  exit 0
} catch {
  Write-Host ('  [X] Could not download Python: ' + $_.Exception.Message)
  exit 1
}
